from contextlib import contextmanager
import json
from pathlib import Path
from unittest.mock import Mock

import pytest
from scripts.sync_worker import local_lock, publish, run_job


def read(directory):
    return json.loads((directory/'sync-worker-status.json').read_text())


def session(importer, recap):
    @contextmanager
    def opened():
        yield importer, recap
    return opened


def test_success_publishes_import_and_recap_phases_without_sensitive_metadata(tmp_path):
    def importer():
        assert read(tmp_path)['phase']=='importing'
        return dict(status='success', station_count=9812, price_count=30000, database_url='private secret', error_summary='private error')
    def recap():
        assert read(tmp_path)['phase']=='aggregating'
        assert read(tmp_path)['import']['station_count']==9812
    assert run_job(session(importer,recap),tmp_path)==0
    state=read(tmp_path)
    assert state['state']=='success' and state['last_success_at'] and state['recap_ms']>=0
    assert state['total_ms']>=0 and state['finished_at'] and state['run_id']
    assert 'private' not in json.dumps(state) and 'database_url' not in state['import']


def test_partial_import_refreshes_recap_without_advancing_last_full_success(tmp_path):
    publish(tmp_path/'sync-worker-status.json',{'last_success_at':'2026-10-25T00:00:00+00:00'})
    recap=Mock()
    assert run_job(session(lambda:dict(status='partial',error_count=1),recap),tmp_path)==2
    assert read(tmp_path)['state']=='partial' and read(tmp_path)['last_success_at']=='2026-10-25T00:00:00+00:00'
    recap.assert_called_once()


def test_db_lock_skip_does_not_rebuild_recap(tmp_path):
    recap=Mock()
    assert run_job(session(lambda:dict(status='skipped_locked'),recap),tmp_path)==0
    assert read(tmp_path)['state']=='skipped_locked'
    recap.assert_not_called()


def test_alerts_run_only_after_success_and_failure_preserves_freshness(tmp_path):
    delivery = Mock(side_effect=RuntimeError('private endpoint'))
    assert run_job(session(lambda:dict(status='success'),Mock()),tmp_path,after_sync=delivery)==0
    delivery.assert_called_once()
    state = read(tmp_path)
    assert state['state']=='success' and state['last_success_at']
    assert state['notifications']=={'status':'failed','error_type':'RuntimeError'}
    assert run_job(session(lambda:dict(status='partial'),Mock()),tmp_path,after_sync=delivery)==2
    delivery.assert_called_once()


@pytest.mark.parametrize('phase',['connecting','importing','aggregating','cleanup'])
def test_failures_exit_nonzero_preserve_last_success_and_redact_exception(tmp_path,phase,caplog):
    publish(tmp_path/'sync-worker-status.json',{'last_success_at':'old success'})
    def fail():
        raise RuntimeError('password=never-log-this')
    @contextmanager
    def opened():
        if phase=='connecting':fail()
        yield (fail if phase=='importing' else lambda:dict(status='success')), (fail if phase=='aggregating' else lambda:None)
        if phase=='cleanup':fail()
    assert run_job(opened,tmp_path)==1
    state=read(tmp_path)
    assert state['state']=='failed' and state['error_type']=='RuntimeError'
    assert state['last_success_at']=='old success'
    assert 'never-log-this' not in json.dumps(state) and 'never-log-this' not in caplog.text


def test_local_lock_spans_recap_and_skipped_instance_cannot_replace_active_status(tmp_path):
    path=tmp_path/'sync-worker-status.json'
    publish(path,{'state':'running','run_id':'active'})
    opened=Mock()
    with local_lock(tmp_path/'sync-worker.lock'):
        assert run_job(opened,tmp_path)==0
    opened.assert_not_called()
    assert read(tmp_path)=={'state':'running','run_id':'active'}
    # It is released after the first owner exits.
    assert run_job(session(lambda:dict(status='success'),lambda:None),tmp_path)==0


def test_status_publication_keeps_complete_previous_json_until_replace(tmp_path,monkeypatch):
    path=tmp_path/'sync-worker-status.json'
    publish(path,{'state':'old'})
    import os
    replace=os.replace
    def observe(source,target):
        assert read(tmp_path)=={'state':'old'}
        assert json.loads(Path(source).read_text())=={'state':'new'}
        replace(source,target)
    monkeypatch.setattr(os,'replace',observe)
    publish(path,{'state':'new'})
    assert read(tmp_path)=={'state':'new'}
    assert len(list(tmp_path.glob('.sync-*.tmp')))==0
