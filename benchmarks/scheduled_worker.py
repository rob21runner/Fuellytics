"""Read public APIs while the real scheduled Fuellytics job updates PostgreSQL and recaps."""
import argparse
from collections import defaultdict
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from statistics import median
import subprocess
import time

import httpx

ROOT=Path(__file__).resolve().parents[1]
STATUS=ROOT/'.private/sync-worker-status.json'


def read_status():
    try:return json.loads(STATUS.read_text(encoding='utf-8'))
    except (OSError,ValueError):return {}


def summarize(values):
    if not values:return {'count':0}
    ordered=sorted(values)
    return dict(count=len(values),median_ms=round(median(values),2),p95_ms=round(ordered[min(len(values)-1,int(len(values)*.95))],2),max_ms=round(max(values),2))


def run(origin,output):
    previous=read_status().get('run_id')
    before={}
    with httpx.Client(base_url=origin,timeout=10,trust_env=False) as client:
        response=client.get('/stations/13122001');response.raise_for_status()
        before=response.json()['location']
        health_before=client.get('/health').json()
        shell=Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe'
        subprocess.run([str(shell),'-NoProfile','-NonInteractive','-File',str(ROOT/'scripts/windows-sync.ps1'),'-Action','Run'],
            cwd=ROOT,stdout=subprocess.DEVNULL,check=True,timeout=30,creationflags=subprocess.CREATE_NO_WINDOW)
        errors,timings,phases=[],defaultdict(list),defaultdict(int)
        started=time.perf_counter();state={};recap_reads=0
        while time.perf_counter()-started<600:
            state=read_status()
            if state.get('run_id')==previous and time.perf_counter()-started>30:
                errors.append('Scheduled worker did not publish its start within 30 seconds');break
            if state.get('run_id')!=previous and state.get('state') not in (None,'running'):
                break
            active=state.get('run_id')!=previous and state.get('state')=='running'
            paths=[('map','/stations',dict(x_min=5.2,x_max=5.5,y_min=43.4,y_max=43.7,fuel='E10')),
                   ('detail','/stations/13122001',None),('zones','/map/zones',dict(zone_type='departement',fuel='E10')),
                   ('recap','/recap',dict(fuel='E10',zone='france')),('health','/health',None)]
            for kind,path,params in paths:
                tick=time.perf_counter()
                try:
                    response=client.get(path,params=params)
                    if response.status_code!=200:
                        errors.append(f'{kind}: HTTP {response.status_code}');continue
                    body=response.json()
                    if kind=='map' and (not isinstance(body,list) or not body):errors.append('Empty occupied viewport')
                    if kind=='detail' and body.get('id')!=13122001:errors.append('Station detail missing')
                    if kind=='health' and body.get('db')!='ok':errors.append('DB unavailable')
                    if kind=='zones' and not isinstance(body.get('zones'),list):errors.append('Invalid zone response')
                    if kind=='recap':recap_reads+=1
                    if active:
                        timings[kind].append((time.perf_counter()-tick)*1000)
                        phases[state['phase']]+=1
                except (httpx.HTTPError,ValueError) as exc:errors.append(f'{kind}: {type(exc).__name__}')
            time.sleep(.1)
        else:errors.append('Scheduled sync exceeded ten minutes')
        after=client.get('/stations/13122001');after.raise_for_status()
        preserved=all(after.json()['location'].get(key)==before.get(key) for key in ('lat','lon','source','confidence'))
        if not preserved:errors.append('Manual Ventabren display correction changed')
        health_after=client.get('/health').json()
        if state.get('state')!='success':errors.append('Scheduled job did not fully succeed')
        if health_after.get('stale') or health_after.get('db')!='ok':errors.append('Post-sync health is not fresh')
        if not any(timings.values()):errors.append('No reads observed during the scheduled job')
        report=dict(checked_at=datetime.now(timezone.utc).isoformat(),real_scheduled_task=True,
            real_official_source=True,health_before=health_before,health_after=health_after,
            job=state,reads_during_update={k:summarize(v) for k,v in timings.items()},phase_reads=dict(phases),
            recap_json_reads=recap_reads,ventabren_correction_preserved=preserved,errors=errors)
        output.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
        print(json.dumps(report,ensure_ascii=True))
        if errors:raise SystemExit(1)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--origin',default='http://127.0.0.1:8010')
    parser.add_argument('--output',type=Path,default=ROOT/'benchmarks/scheduled-worker.json')
    args=parser.parse_args();run(args.origin,args.output)
