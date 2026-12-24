"""One independent sync in the Anaconda Fuellytics process, with private audit files."""
from contextlib import contextmanager
from datetime import datetime, timezone
import errno
import importlib.util
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import sys
import tempfile
from time import perf_counter
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / '.private'
log = logging.getLogger('fuellytics.sync-worker')


class AlreadyRunning(Exception):
    pass


@contextmanager
def local_lock(path):
    """Hold across both the committed import and atomic recap publication."""
    with open(path, 'a+b') as stream:
        if stream.tell() == 0:
            stream.write(b'0')
            stream.flush()
        stream.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EAGAIN):
                raise AlreadyRunning() from None
            raise
        try:
            yield
        finally:
            stream.seek(0)
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def publish(path, state):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                         prefix='.sync-', suffix='.tmp', delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(state, stream, default=str, indent=2)
            stream.write('\n')
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def run_job(open_job, directory=PRIVATE, after_sync=None):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / 'sync-worker-status.json'
    try:
        with local_lock(directory / 'sync-worker.lock'):
            try:
                previous = json.loads(path.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                previous = {}
            state = dict(run_id=str(uuid4()), state='running', phase='connecting',
                         started_at=utc_now(), last_success_at=previous.get('last_success_at'))
            started = perf_counter()
            publish(path, state)
            log.info('Sync started run_id=%s', state['run_id'])
            try:
                with open_job() as (importer, recap):
                    state['phase'] = 'importing'
                    publish(path, state)
                    result = importer()
                    if result.get('status') not in ('success', 'partial', 'skipped_locked'):
                        raise ValueError('Unexpected import status')
                    # Whitelist public metrics; no URL, credential or raw exception is persisted.
                    state['import'] = {k: v for k, v in result.items() if k in (
                        'status', 'station_count', 'price_count', 'rupture_count', 'insert_count',
                        'update_count', 'error_count', 'download_ms', 'parse_ms', 'database_ms',
                        'history_insert_count', 'source_updated_at')}
                    if result['status'] in ('success', 'partial'):
                        state['phase'] = 'aggregating'
                        publish(path, state)
                        tick = perf_counter()
                        recap()
                        state['recap_ms'] = round((perf_counter()-tick)*1000)
                    state['state'] = result['status']
                    code = 2 if result['status'] == 'partial' else 0
                    if result['status'] == 'success' and after_sync is not None:
                        try:
                            state['notifications'] = after_sync()
                        except Exception as exc:
                            state['notifications'] = {'status': 'failed', 'error_type': type(exc).__name__}
                            log.error('Notification job failed error=%s', type(exc).__name__)
                if result['status'] == 'success':
                    state['last_success_at'] = utc_now()
            except Exception as exc:
                state.update(state='failed', error_type=type(exc).__name__)
                log.error('Sync failed phase=%s error=%s', state['phase'], type(exc).__name__)
                code = 1
            state.update(finished_at=utc_now(), total_ms=round((perf_counter()-started)*1000))
            publish(path, state)
            log.info('Sync finished run_id=%s state=%s total_ms=%s',
                     state['run_id'], state['state'], state['total_ms'])
            return code
    except AlreadyRunning:
        # Do not replace the status of the instance which is still running.
        log.info('Sync skipped: local worker already running')
        return 0


@contextmanager
def runtime_job():
    spec = importlib.util.spec_from_file_location('robcore_bridge', ROOT/'scripts/robcore-db.py')
    bridge = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bridge)
    with bridge.connection_environment('runtime') as environment:
        # This is a dedicated process; configure it before db.py is imported.
        os.environ.update(environment)
        sys.path.insert(0, str(ROOT))
        os.chdir(ROOT)
        from db import engine
        from fetch_data import fetch_and_store
        from routes.recap import calculate_zones
        try:
            yield fetch_and_store, calculate_zones
        finally:
            engine.dispose()


def main():
    PRIVATE.mkdir(exist_ok=True)
    handler = RotatingFileHandler(PRIVATE/'sync-worker.log', maxBytes=1_000_000,
                                  backupCount=3, encoding='utf-8')
    handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s'))
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    try:
        return run_job(runtime_job, after_sync=send_price_notifications)
    finally:
        handler.close()
        log.removeHandler(handler)


def send_price_notifications():
    from db import engine
    from push_alerts import dispatch

    return dispatch(engine)


if __name__ == '__main__':
    raise SystemExit(main())
