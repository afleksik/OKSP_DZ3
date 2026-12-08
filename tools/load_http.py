"""Open-loop, bounded HTTP read load for an isolated local clinic.

This is preparation, not a capacity/SLO decision. Login and warm-up excluded.
All attempted arrivals, drops and response failures are recorded separately.
"""
from __future__ import annotations
import argparse
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime, timezone
from http.cookiejar import CookieJar
import json
import math
from pathlib import Path
import random
import bisect
import platform
import statistics
import threading
import time
import urllib.error
import urllib.parse
import urllib.request


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def percentile(values, share):
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(share * len(ordered)) - 1)]


def local_base(value):
    parsed = urllib.parse.urlsplit(value)
    if parsed.scheme != 'http' or parsed.hostname not in ('127.0.0.1', 'localhost'):
        raise ValueError('Only isolated localhost HTTP targets are permitted')
    if parsed.port not in (5322, 5323) or parsed.path not in ('', '/'):
        raise ValueError('Use reserved isolated ports 5322 or 5323')
    return value.rstrip('/')


def session(base):
    cookies = CookieJar()
    login = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cookies), NoRedirect())
    body = urllib.parse.urlencode({'login':'registrar','password':'portal'}).encode()
    try:
        response = login.open(base+'/login', data=body, timeout=30)
    except urllib.error.HTTPError as exc:
        response = exc
    response.read(); response.close()
    if response.code != 302 or not list(cookies):
        raise RuntimeError('Login did not set a session cookie and return 302')
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cookies), NoRedirect())


def request_once(opener, base, path, marker, timeout, scheduled=None):
    started = time.perf_counter()
    code = 0; body = b''; error = ''; headers = {}; location = ''
    try:
        try:
            response = opener.open(base+path, timeout=timeout)
        except urllib.error.HTTPError as exc:
            response = exc
        code = response.code; headers = response.headers
        location = headers.get('Location',''); body = response.read(); response.close()
    except Exception as exc:
        error = f'{type(exc).__name__}: {exc}'
    done = time.perf_counter()
    success = code == 200 and marker.encode() in body and not location
    return {'path':path,'status':code,'ok':success,'error':error,
            'wall_ms':(done-started)*1000,
            'arrival_to_completion_ms':(done-(scheduled or started))*1000,
            'scheduling_delay_ms':(started-(scheduled or started))*1000,
            'bytes':len(body),'server_ms':headers.get('X-Response-Time-ms')}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', required=True, type=local_base)
    parser.add_argument('--rate', required=True, type=float)
    parser.add_argument('--duration', type=float, default=15)
    parser.add_argument('--clients', type=int, default=4)
    parser.add_argument('--warmup', type=int, default=2)
    parser.add_argument('--mode', choices=('slots','mixed'), default='slots')
    parser.add_argument('--weights', default='',
        help='comma-separated weights for mixed paths: slots,journal,card,summary')
    parser.add_argument('--seed', type=int, default=20261206,
        help='deterministic weighted choice seed')
    parser.add_argument('--service-id', type=int, default=1)
    parser.add_argument('--visit-id', type=int, default=1)
    parser.add_argument('--date-from', default='')
    parser.add_argument('--date-to', default='')
    parser.add_argument('--timeout', type=float, default=30)
    parser.add_argument('--out', required=True, type=Path)
    args = parser.parse_args()
    if not (0 < args.rate <= 200 and 0 < args.duration <= 300 and 0 < args.clients <= 32):
        parser.error('Safety bounds: rate <= 200, duration <= 300, clients <= 32')
    params = {'service_id': args.service_id}
    for key in ('date_from','date_to'):
        if getattr(args,key): params[key]=getattr(args,key)
    paths = [('/appointments/new?'+urllib.parse.urlencode(params), 'Выбранная услуга')]
    if args.mode == 'mixed':
        paths += [('/appointments?status=booked&size=20','Журнал приёмов'),
                  (f'/appointments/{args.visit_id}', 'Талон #'),
                  ('/summary', 'Сводка нагрузки')]
    weights = None; cumulative = None; rng = None
    if args.weights:
        if args.mode != 'mixed':
            parser.error('--weights applies to mixed mode only')
        try:
            weights = [float(part) for part in args.weights.split(',')]
        except ValueError:
            parser.error('weights must be numbers')
        if len(weights) != len(paths) or any(value <= 0 for value in weights):
            parser.error('need %d positive weights' % len(paths))
        total = sum(weights); cumulative = []; running = 0.0
        for value in weights:
            running += value / total; cumulative.append(running)
        rng = random.Random(args.seed)
    openers = [session(args.base) for _ in range(args.clients)]
    # Serial warm-up per client: no hidden concurrent load before measurement.
    for opener in openers:
        for _ in range(args.warmup):
            for path, marker in paths:
                result = request_once(opener,args.base,path,marker,args.timeout)
                if not result['ok']:
                    raise RuntimeError(f'Warm-up failed: {result}')
    local = threading.local()
    available = list(openers); access = threading.Lock()
    def once(path, marker, scheduled):
        with access: opener = available.pop()
        try: return request_once(opener,args.base,path,marker,args.timeout,scheduled)
        finally:
            with access: available.append(opener)
    count = math.floor(args.rate*args.duration)
    pending = set(); all_futures=[]; dropped=0
    stamp = datetime.now(timezone.utc).isoformat()
    start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=args.clients) as executor:
        for index in range(count):
            target = start+index/args.rate
            delay=target-time.perf_counter()
            if delay > 0: time.sleep(delay)
            pending={future for future in pending if not future.done()}
            if len(pending) >= args.clients:
                dropped += 1
                continue
            if cumulative is None:
                path,marker=paths[index % len(paths)]
            else:
                path,marker=paths[bisect.bisect_left(cumulative, rng.random())]
            future=executor.submit(once,path,marker,target)
            pending.add(future); all_futures.append(future)
        # Keep the requested observation window even after the last arrival.
        remaining=start+args.duration-time.perf_counter()
        if remaining>0: time.sleep(remaining)
        wait(all_futures)
    elapsed=time.perf_counter()-start
    results=[future.result() for future in all_futures]
    walls=[row['wall_ms'] for row in results]
    summary={'prepared_part_only':True,'timestamp_utc':stamp,
      'base':args.base,'rate_target_rps':args.rate,'duration_s':args.duration,
      'elapsed_with_drain_s':elapsed,'clients':args.clients,'mode':args.mode,
      'warmup_per_client_per_path':args.warmup,'paths':paths,
      'planned_arrivals':count,'started':len(results),'dropped_arrivals':dropped,
      'weights':weights,'weight_seed':args.seed if weights else None,
      'completed':len(results),'failed':sum(not row['ok'] for row in results),
      'completed_rps_over_full_elapsed':len(results)/elapsed,
      'latency_ms':{'p50':statistics.median(walls) if walls else None,
                    'p95_nearest_rank':percentile(walls,.95),
                    'max':max(walls) if walls else None},
      'host':{'platform':platform.platform(),'python':platform.python_version()},
      'samples':results}
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({k:v for k,v in summary.items() if k!='samples'},ensure_ascii=False,indent=2))
    return 0 if not summary['failed'] and not dropped else 1


if __name__=='__main__':
    raise SystemExit(main())
