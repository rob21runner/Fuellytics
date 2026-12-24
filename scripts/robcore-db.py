"""Use RobCore's private per-app DB handoff through a short-lived SSH tunnel.

No credentials are printed. Run from the Fuellytics repository root.
"""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
LAB = ROOT.parent / "RobCore/.private/vmware/ubuntu-clean"
PRIVATE = ROOT / ".private"


def ssh_args():
    return ["ssh", "-i", str(LAB / "id_ed25519"), "-o", "IdentitiesOnly=yes",
            "-o", "StrictHostKeyChecking=yes", "-o", "UserKnownHostsFile=" + str(LAB / "known_hosts"),
            "-o", "ConnectTimeout=10", "-o", "BatchMode=yes", "lab@" + (LAB / "address.txt").read_text().strip()]


def remote(command):
    return subprocess.run(ssh_args() + [command], capture_output=True, check=True).stdout


def provision():
    result = remote("sudo docker exec robcore-worker-1 python -m app.project_database fuellytics --label Fuellytics")
    PRIVATE.mkdir(exist_ok=True)
    for role in ("owner", "runtime"):
        raw = remote("sudo docker exec robcore-worker-1 cat /var/lib/robcore/handoff/app-fuellytics." + role + ".json")
        config = json.loads(raw)
        if not all(k in config for k in ("user", "password", "dbname")):
            raise RuntimeError("Incomplete handoff")
        (PRIVATE / ("robcore." + role + ".json")).write_bytes(raw)
    print("RobCore Fuellytics database provisioned; private handoffs saved.")


@contextmanager
def connection_environment(role='runtime'):
    from sqlalchemy.engine import URL
    config = json.loads((PRIVATE / ("robcore." + role + ".json")).read_text())
    # Reserve an ephemeral loopback port; fail if another process claims it before SSH.
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    args = ssh_args()
    args[-1:-1] = ["-N", "-L", f"127.0.0.1:{port}:127.0.0.1:55432", "-o", "ExitOnForwardFailure=yes"]
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    with subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, creationflags=flags) as tunnel:
        try:
            for _ in range(100):
                if tunnel.poll() is not None:
                    raise RuntimeError("SSH tunnel failed")
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=0.1):
                        break
                except OSError:
                    time.sleep(0.1)
            else:
                raise RuntimeError("SSH tunnel timed out")
            env = os.environ.copy()
            env["DATABASE_URL"] = URL.create("postgresql+psycopg", username=config["user"], password=config["password"],
                host="127.0.0.1", port=port, database=config["dbname"]).render_as_string(hide_password=False)
            env["ENVIRONMENT"] = "production"
            yield env
        finally:
            tunnel.terminate()
            tunnel.wait(timeout=10)


def run(role, command):
    with connection_environment(role) as env:
        return subprocess.run(command, env=env, cwd=ROOT).returncode


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("provision", "run"))
    parser.add_argument("--role", choices=("owner", "runtime"), default="runtime")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    try:
        if args.action == "provision":
            provision()
        else:
            command = args.command[1:] if args.command[:1] == ["--"] else args.command
            if not command:
                parser.error("run requires a command after --")
            raise SystemExit(run(args.role, command))
    except (subprocess.CalledProcessError, RuntimeError) as exc:
        raise SystemExit("RobCore connection failed: " + type(exc).__name__) from None
