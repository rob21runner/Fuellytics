"""Install/start the France routing build on the known running RobCore VM."""
import argparse
import importlib.util
import json
from pathlib import Path
import shlex
import subprocess
import time

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('robcore_bridge',ROOT/'scripts/robcore-db.py')
bridge=importlib.util.module_from_spec(spec);spec.loader.exec_module(bridge)
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('action',choices=['prepare','status','start','wait','stop'])
args=parser.parse_args()
if args.action=='stop':
    # Only app-owned routing work is stopped. PostgreSQL and RobCore stay up.
    bridge.remote('sudo touch /srv/fuellytics-routing/disabled')
    bridge.remote('sudo systemctl stop fuellytics-routing-prepare.service')
    bridge.remote("for name in fuellytics-osmium fuellytics-osrm-extract fuellytics-osrm-partition fuellytics-osrm-customize; do if sudo docker ps --format '{{.Names}}' | grep -Fxq \"$name\"; then sudo docker stop -t 10 \"$name\"; fi; done")
    bridge.remote('if test -f /srv/fuellytics-routing/osrm-france.compose.yml; then sudo docker compose -f /srv/fuellytics-routing/osrm-france.compose.yml down; fi')
    bridge.remote("set -e; if sudo swapon --show=NAME --noheadings | grep -Fxq /srv/fuellytics-routing/build.swap; then sudo swapoff /srv/fuellytics-routing/build.swap; fi; sudo rm -f -- /srv/fuellytics-routing/build.swap")
    (ROOT/'.private/robcore.routing.json').unlink(missing_ok=True)
    print('Local routing stopped; temporary swap released; source data retained.')
    raise SystemExit(0)
if args.action=='wait':
    print('Waiting for the national graph; existing application remains available.',flush=True)
    for attempt in range(1080):
        state=bridge.remote("if test -f /srv/fuellytics-routing/disabled; then echo disabled; elif test -f /srv/fuellytics-routing/data/ready; then echo ready; elif systemctl is-failed --quiet fuellytics-routing-prepare.service; then echo failed; else echo preparing; fi").decode().strip()
        if state=='disabled':
            raise SystemExit('Local routing was disabled.')
        if state=='ready':
            args.action='start'
            break
        if state=='failed':
            raise RuntimeError('National preparation failed; inspect provision-routing.py status')
        if attempt%6==0:print('National preparation still running.',flush=True)
        time.sleep(10)
    else:
        raise TimeoutError('National preparation has not completed within three hours')
if args.action=='prepare':
    state=bridge.remote("if systemctl is-active --quiet fuellytics-routing-prepare.service; then echo running; elif test -f /srv/fuellytics-routing/data/ready; then echo ready; else echo resumable; fi").decode().strip()
    if state=='running':
        raise SystemExit('Preparation already running; use status or wait.')
    if state=='ready':
        raise SystemExit('Graph already prepared; use start. Build future updates in a separate data directory.')
    bridge.remote('sudo install -d -m 755 /srv/fuellytics-routing')
    bridge.remote('sudo systemctl reset-failed fuellytics-routing-prepare.service 2>/dev/null || true')
    for name in ['prepare-osrm-france.sh','osrm-france.compose.yml']:
        command='sudo tee '+shlex.quote('/srv/fuellytics-routing/'+name)+' >/dev/null'
        subprocess.run(bridge.ssh_args()+[command],input=(ROOT/'deploy'/name).read_bytes().replace(b'\r\n',b'\n'),check=True)
    print(bridge.remote('sudo systemd-run --unit=fuellytics-routing-prepare --property=RuntimeMaxSec=10800 /bin/bash /srv/fuellytics-routing/prepare-osrm-france.sh').decode())
elif args.action=='status':
    print(bridge.remote("sudo systemctl show fuellytics-routing-prepare -p ActiveState -p SubState -p ExecMainStatus; sudo journalctl -u fuellytics-routing-prepare -n 6 --no-pager; sudo stat -c '%n %s bytes' /srv/fuellytics-routing/data/* 2>/dev/null; free -m; df -h /; sudo docker ps --filter name=fuellytics --format '{{.Names}} {{.Status}}'; sudo docker ps --filter name=fuellytics --format '{{.Names}}' | while read -r container; do sudo docker stats --no-stream --format '{{.Name}} cpu={{.CPUPerc}} memory={{.MemUsage}} io={{.BlockIO}}' \"$container\"; done").decode())
else:
    print(bridge.remote('test ! -f /srv/fuellytics-routing/disabled && test -f /srv/fuellytics-routing/data/ready && sudo docker compose -f /srv/fuellytics-routing/osrm-france.compose.yml up -d').decode())
    result=subprocess.run(bridge.ssh_args()+['python3 -'],input=(ROOT/'deploy/verify-osrm-france.py').read_bytes(),capture_output=True,check=True)
    report=json.loads(result.stdout)
    report['image_digest']=bridge.remote('sudo cat /srv/fuellytics-routing/image-digest.txt').decode().strip()
    report['source_md5']=bridge.remote('sudo cat /srv/fuellytics-routing/data/france-latest.osm.pbf.md5').decode().split()[0]
    report['prepared_at']=bridge.remote('sudo cat /srv/fuellytics-routing/data/ready').decode().strip()
    (ROOT/'benchmarks/osrm-france.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    (ROOT/'.private/robcore.routing.json').write_text(json.dumps({'provider':'osrm','remote_port':55000,'coverage':report['coverage']})+'\n',encoding='utf-8')
    print(json.dumps(report))
    # Preparation is complete: release only the swap file created by this job.
    print(bridge.remote("set -e; if sudo swapon --show=NAME --noheadings | grep -Fxq /srv/fuellytics-routing/build.swap; then sudo swapoff /srv/fuellytics-routing/build.swap; fi; sudo rm -f -- /srv/fuellytics-routing/build.swap").decode())
