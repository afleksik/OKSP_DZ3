"""Sequential per-operation HTTP measurement on one fixed data volume.

One warm-up per operation, then N repeats in one client.  This is not a load
test: it shows the cost of one operation, which is then compared by volume.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import platform
import statistics
import urllib.parse

from load_http import local_base, request_once, session

OPERATIONS = {
    'journal': ('/appointments?status=booked&size=20', 'Журнал приёмов'),
    'journal_all': ('/appointments?size=20', 'Журнал приёмов'),
    'card': ('/appointments/{visit_id}', 'Талон #'),
    'slots': ('/appointments/new?service_id={service_id}', 'Выбранная услуга'),
    'summary': ('/summary', 'Сводка нагрузки'),
    'summary_30': ('/summary?date_from={d30}&date_to={today}', 'Сводка нагрузки'),
}


def percentile(values, share):
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(share * len(ordered)) - 1)]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--base', required=True, type=local_base)
    p.add_argument('--out', required=True, type=Path)
    p.add_argument('--repeats', type=int, default=25)
    p.add_argument('--service-id', type=int, default=1)
    p.add_argument('--visit-id', type=int, default=1)
    p.add_argument('--ops', default='journal,card,slots,summary')
    args = p.parse_args()
    if not 5 <= args.repeats <= 60:
        p.error('repeats must be 5..60')
    from datetime import date, timedelta
    today = date.today()
    fmt = {'visit_id': args.visit_id, 'service_id': args.service_id,
           'today': today.isoformat(), 'd30': (today - timedelta(days=30)).isoformat()}
    opener = session(args.base)
    rows = []
    for name in args.ops.split(','):
        if name not in OPERATIONS:
            p.error('unknown operation %r' % name)
        template, marker = OPERATIONS[name]
        path = template.format(**fmt)
        request_once(opener, args.base, path, marker, 30)  # warm-up
        walls, server, sizes, statuses = [], [], [], []
        for _ in range(args.repeats):
            result = request_once(opener, args.base, path, marker, 30)
            walls.append(result['wall_ms']); sizes.append(result['bytes'])
            statuses.append(result['status'])
            if result['server_ms']:
                try: server.append(float(result['server_ms']))
                except ValueError: pass
            if not result['ok']:
                raise RuntimeError('request failed: %r' % result)
        rows.append({'operation': name, 'path': path, 'status': statuses[-1],
                     'repeats': args.repeats,
                     'p50_ms': round(statistics.median(walls), 1),
                     'p95_ms': round(percentile(walls, .95), 1),
                     'max_ms': round(max(walls), 1),
                     'mean_ms': round(statistics.fmean(walls), 1),
                     'server_p50_ms': round(statistics.median(server), 1) if server else None,
                     'bytes': sizes[-1], 'kb': round(sizes[-1] / 1024, 1)})
    out = {'timestamp_utc': datetime.now(timezone.utc).isoformat(),
           'base': args.base, 'repeats': args.repeats, 'warmup': 1,
           'host': {'platform': platform.platform(), 'python': platform.python_version()},
           'operations': rows}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(out, ensure_ascii=False, indent=2) + '\n')
    for row in rows:
        print('%-12s p50 %7.1f p95 %7.1f max %7.1f ms  %5.1f KB'
              % (row['operation'], row['p50_ms'], row['p95_ms'], row['max_ms'], row['kb']))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
