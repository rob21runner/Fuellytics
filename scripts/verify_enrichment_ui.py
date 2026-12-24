"""Launch current app code for UI QA without optional lifecycle notifications."""
import httpx
from pathlib import Path
import socket
import subprocess
import sys
import time
import argparse

parser = argparse.ArgumentParser()
parser.add_argument('--station-id', type=int, default=13090017)
parser.add_argument('--script', default='scripts/verify_enrichment_ui.cjs')
args = parser.parse_args()

ROOT = Path(__file__).resolve().parents[1]
with socket.socket() as sock:
    sock.bind(('127.0.0.1', 0))
    port = sock.getsockname()[1]
origin = f'http://127.0.0.1:{port}'
with subprocess.Popen([sys.executable, '-m', 'uvicorn', 'main:app', '--host', '127.0.0.1', '--port', str(port),
                       '--lifespan', 'off', '--log-level', 'error'], cwd=ROOT) as server:
    try:
        with httpx.Client(timeout=1, trust_env=False) as client:
            for _ in range(100):
                if server.poll() is not None:
                    raise RuntimeError('QA server failed')
                try:
                    if client.get(origin + '/health').status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(.1)
            else:
                raise RuntimeError('QA server timed out')
        result = subprocess.run(['node', args.script, origin, str(args.station_id)], cwd=ROOT)
        raise SystemExit(result.returncode)
    finally:
        server.terminate()
        server.wait(timeout=10)
