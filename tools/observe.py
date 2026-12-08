"""Run one bounded local load and capture resources plus non-reset SQL snapshots."""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import json
import re
from pathlib import Path
import subprocess
import sys
import threading
import time

CONN_SQL = (
    "SELECT pg_backend_pid(), "
    "count(*) FILTER (WHERE datname=current_database()), "
    "count(*) FILTER (WHERE datname=current_database() AND state='active'), "
    "(SELECT count(*) FROM pg_locks WHERE NOT granted), "
    "(SELECT count(*) FROM pg_stat_activity "
    " WHERE wait_event_type='Lock' AND datname=current_database()) "
    "FROM pg_stat_activity"
)

SQL = """
SELECT coalesce(json_agg(s), '[]'::json) FROM (
 SELECT queryid::text, calls, total_exec_time, rows, shared_blks_hit,
        shared_blks_read, temp_blks_read, temp_blks_written, query
 FROM public.pg_stat_statements
 WHERE dbid=(SELECT oid FROM pg_database WHERE datname=current_database())
   AND query NOT LIKE '%pg_stat_statements%'
 ORDER BY queryid
) s;
"""


def command(args):
    result = subprocess.run(args, capture_output=True, text=True, timeout=60)
    if result.returncode:
        raise RuntimeError(f'{args!r}: {result.stderr}')
    return result.stdout


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--project-dir', required=True, type=Path)
    p.add_argument('--out-dir', required=True, type=Path)
    p.add_argument('--base', required=True)
    p.add_argument('--rate', required=True, type=float)
    p.add_argument('--duration', type=float, default=15)
    p.add_argument('--clients', type=int, default=4)
    p.add_argument('--mode', choices=('slots','mixed'), default='slots')
    p.add_argument('--weights', default='', help='weights for mixed paths')
    args=p.parse_args()
    root=args.project_dir.resolve()
    if not (root / 'docker-compose.yml').exists():
        p.error('docker-compose.yml not found in the project directory')
    compose=['docker','compose','--project-directory',str(root)]
    config=json.loads(command(compose+['config','--format','json']))
    if not config['name'].startswith('lancet-dz'):
        p.error('Unexpected Compose project name')
    args.out_dir.mkdir(parents=True,exist_ok=True)
    ids=command(compose+['ps','-q','api','db']).split()
    if len(ids)!=2: raise RuntimeError('Expected exactly api and db containers')
    db_name=config['services']['db']['environment']['POSTGRES_DB']
    sql_command=compose+['exec','-T','db','psql','-U','portal','-d',db_name,'-At','-c',SQL]
    def snapshot(name):
        raw=command(sql_command)
        (args.out_dir/name).write_text(json.dumps(json.loads(raw),ensure_ascii=False,indent=2)+'\n')
    metadata={'timestamp_utc':datetime.now(timezone.utc).isoformat(),
      'compose_name':config['name'],'containers':json.loads(command(['docker','inspect',*ids])),
      'logical_cpu_count':__import__('os').cpu_count(),
      'docker_info':json.loads(command(['docker','info','--format','{{json .}}']))}
    # inspect/info expose only this local disposable lab, not external credentials.
    (args.out_dir/'environment.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2)+'\n')
    snapshot('sql-before.json')
    db_proc=subprocess.Popen(compose+['exec','-T','db','psql','-U','portal','-d',db_name,'-At'],
                             stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE,text=True)
    db_proc.stdin.write(CONN_SQL+';\n\\watch 1\n'); db_proc.stdin.flush()
    db_samples=[]
    def read_db():
        for line in db_proc.stdout:
            parts=line.strip().split('|')
            if len(parts)!=5: continue
            try: values=[int(part) for part in parts]
            except ValueError: continue
            db_samples.append({'at_utc':datetime.now(timezone.utc).isoformat(),
              'backend_pid':values[0],'connections':values[1],'active':values[2],
              'waiting_lock_sessions':values[3],'ungranted_locks':values[4]})
    db_reader=threading.Thread(target=read_db,daemon=True); db_reader.start()
    sampler=subprocess.Popen(['docker','stats','--format','{{json .}}',*ids],
                             stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    samples=[]
    def read_stats():
        for line in sampler.stdout:
            # docker stats writes ANSI cursor codes even through a pipe,
            # which would make every line fail to parse.
            clean=re.sub(r'\x1b\[[0-9;]*[A-Za-z]', '', line).strip()
            if not clean: continue
            try: value=json.loads(clean)
            except json.JSONDecodeError: continue
            samples.append({'at_utc':datetime.now(timezone.utc).isoformat(),'docker':value})
    reader=threading.Thread(target=read_stats,daemon=True); reader.start()
    started=time.monotonic()
    try:
        cmd=[sys.executable,str(root/'tools/load_http.py'),'--base',args.base,
             '--rate',str(args.rate),'--duration',str(args.duration),
             '--clients',str(args.clients),'--mode',args.mode,
             '--out',str(args.out_dir/'load.json')]
        if args.weights: cmd += ['--weights',args.weights]
        run=subprocess.run(cmd,capture_output=True,text=True,
                           timeout=args.duration+args.clients*35+60)
        (args.out_dir/'load.stdout.txt').write_text(run.stdout)
        (args.out_dir/'load.stderr.txt').write_text(run.stderr)
        (args.out_dir/'run.json').write_text(json.dumps(
            {'command':cmd,'returncode':run.returncode,'total_elapsed_s':time.monotonic()-started},indent=2)+'\n')
    finally:
        sampler.terminate()
        try: sampler.wait(timeout=10)
        except subprocess.TimeoutExpired: sampler.kill(); sampler.wait(timeout=10)
        reader.join(timeout=10)
        (args.out_dir/'resources.json').write_text(json.dumps(samples,indent=2)+'\n')
        try: db_proc.stdin.close()
        except Exception: pass
        pid=db_samples[0]['backend_pid'] if db_samples else None
        if pid:
            try:
                subprocess.run(compose+['exec','-T','db','psql','-U','portal','-d',db_name,
                    '-At','-c',f'SELECT pg_terminate_backend({pid})'],
                    capture_output=True,timeout=15)
            except Exception: pass
        db_proc.terminate()
        try: db_proc.wait(timeout=10)
        except subprocess.TimeoutExpired: db_proc.kill(); db_proc.wait(timeout=10)
        db_reader.join(timeout=10)
        (args.out_dir/'db-samples.json').write_text(json.dumps(db_samples,indent=2)+'\n')
    snapshot('sql-after.json')
    before=json.loads((args.out_dir/'sql-before.json').read_text())
    after=json.loads((args.out_dir/'sql-after.json').read_text())
    old={row['queryid']:row for row in before}
    metrics=('calls','total_exec_time','rows','shared_blks_hit','shared_blks_read',
             'temp_blks_read','temp_blks_written')
    delta=[]
    for row in after:
        previous=old.get(row['queryid'],{})
        diff={key:row[key]-previous.get(key,0) for key in metrics}
        if diff['calls']>0 and 'pg_stat_activity' not in row['query'] and 'pg_locks' not in row['query']:
            delta.append({'queryid':row['queryid'],'query':row['query'],**diff})
    delta.sort(key=lambda row:row['total_exec_time'],reverse=True)
    (args.out_dir/'sql-delta.json').write_text(json.dumps(delta,ensure_ascii=False,indent=2)+'\n')
    print(f'Captured {len(samples)} resource rows and {len(delta)} SQL deltas; load exit={run.returncode}')
    return run.returncode


if __name__=='__main__': raise SystemExit(main())
