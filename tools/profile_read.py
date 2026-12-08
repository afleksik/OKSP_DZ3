"""Sequential in-process cProfile, separate from HTTP throughput measurements."""
from __future__ import annotations
import argparse
import cProfile
import io
import json
from pathlib import Path
import pstats
import sys
import time

sys.path.insert(0, '/srv')
from app import app


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--path',default='/appointments/new?service_id=1')
    p.add_argument('--repeats',type=int,default=5)
    p.add_argument('--out',type=Path,required=True)
    args=p.parse_args()
    if not 1<=args.repeats<=30: p.error('repeats must be 1..30')
    client=app.test_client()
    assert client.post('/login',data={'login':'registrar','password':'portal'}).status_code==302
    assert client.get(args.path).status_code==200
    profiler=cProfile.Profile(); samples=[]
    profiler.enable()
    for _ in range(args.repeats):
        start=time.perf_counter(); response=client.get(args.path)
        assert response.status_code==200
        samples.append((time.perf_counter()-start)*1000)
    profiler.disable()
    args.out.parent.mkdir(parents=True,exist_ok=True)
    profiler.dump_stats(str(args.out.with_suffix('.prof')))
    stream=io.StringIO()
    pstats.Stats(profiler,stream=stream).strip_dirs().sort_stats('cumulative').print_stats(50)
    args.out.with_suffix('.txt').write_text(stream.getvalue())
    args.out.with_suffix('.json').write_text(json.dumps({
      'kind':'in-process serial cProfile, not HTTP throughput',
      'path':args.path,'repeats':args.repeats,'warmup':1,
      'wall_ms_with_profiler':samples},indent=2)+'\n')
    print(stream.getvalue())


if __name__=='__main__':main()
