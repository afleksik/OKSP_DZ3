"""Read-only smoke contract checks over real HTTP; never follows redirects."""
import argparse
import hashlib
import json
from pathlib import Path
from load_http import session, local_base, NoRedirect
import urllib.request
import urllib.error


def request(opener, url):
    try: response=opener.open(url,timeout=30)
    except urllib.error.HTTPError as exc:response=exc
    body=response.read(); response.close()
    return response, body


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--base',required=True,type=local_base)
    p.add_argument('--out',required=True,type=Path)
    args=p.parse_args()
    guest=urllib.request.build_opener(NoRedirect())
    logged=session(args.base)
    checks=[(guest,'/appointments',302,'/login'),
      (logged,'/appointments',200,'Журнал приёмов'),
      (logged,'/appointments?page=abc',422,'Параметры не приняты'),
      (logged,'/appointments?status=unknown',422,'Параметры не приняты'),
      (logged,'/appointments/99999999',404,'Талон не найден'),
      (logged,'/appointments/new?service_id=1',200,'Выбранная услуга'),
      (logged,'/appointments/new?service_id=99999999',200,'Услуга не найдена'),
      (logged,'/summary',200,'Сводка нагрузки'),
      (logged,'/healthz',200,'ok')]
    rows=[]
    for opener,path,expected,marker in checks:
        response,body=request(opener,args.base+path)
        found=marker in response.headers.get('Location','') if expected==302 else marker.encode() in body
        rows.append({'path':path,'expected_status':expected,'actual_status':response.code,
          'marker':marker,'ok':response.code==expected and found,
          'body_sha256':hashlib.sha256(body).hexdigest()})
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps(rows,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(rows,ensure_ascii=False,indent=2))
    return 0 if all(row['ok'] for row in rows) else 1


if __name__=='__main__':raise SystemExit(main())
