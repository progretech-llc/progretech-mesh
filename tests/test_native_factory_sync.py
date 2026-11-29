"""Native factory observations stay profile scoped and cannot dispatch work."""
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import subprocess

import pytest
from gateway.native_factory import native_factory_status


@pytest.fixture
def native(tmp_path, monkeypatch):
    home = tmp_path/'home'
    home.mkdir()
    platform = SimpleNamespace(kind='hermes', home=home, workspace=tmp_path,
        config={'runtime_home': str(home/'.hermes')}, rows={'progre': {'enabled': True}})
    monkeypatch.setattr('gateway.native_factory.shutil.which', lambda *args, **kwargs: '/local/bin/hermes')
    return platform


def output(args, **kwargs):
    command = args[3:]
    if command[0] == 'kanban':
        payload = json.dumps([
            {'id': 't_one', 'title': 'Current native task', 'assignee': 'progre', 'status': 'running',
             'priority': 0, 'created_at': 1795980000, 'body': 'private prompt', 'result': 'private result',
             'workspace_path': '/private/root', 'session_id': 'private session'},
            {'id': 't_other', 'title': 'Foreign profile', 'assignee': 'other', 'status': 'ready'}])
    elif command == ['cron', 'list', '--all']:
        payload = '''
  abc123 [active]
    Name:      Current native schedule
    Schedule:  every 60m
    Next run:  2026-11-29T20:00:00+00:00
    Script:    private-secret-script.py
    Last run:  2026-11-29T19:00:00+00:00 failed: private credentials
'''
    else:
        payload = '✓ Gateway is running — cron jobs will fire automatically\n  1 active job(s)\n  Next run: 2026-11-29T20:00:00+00:00\n'
    return SimpleNamespace(returncode=0, stdout=payload, stderr='private stderr')


def test_reads_native_queue_and_schedules_without_copying_private_content(native):
    calls = []
    def run(args, **kwargs):
        calls.append((args, kwargs))
        return output(args, **kwargs)
    with patch('gateway.native_factory.subprocess.run', side_effect=run):
        result = native_factory_status(native, 'progre')
    assert result['status'] == 'available'
    assert result['read_only'] is True
    assert result['sync_mode'] == 'observed_native'
    assert result['mesh_office_sync'] == 'separate'
    assert result['kanban']['counts'] == {'running': 1}
    assert result['kanban']['tasks'][0]['id'] == 't_one'
    assert result['schedules']['jobs'] == [{'id': 'abc123', 'state': 'active',
        'name': 'Current native schedule', 'schedule': 'every 60m', 'next_run': '2026-11-29T20:00:00+00:00'}]
    assert result['scheduler']['running'] is True
    assert result['scheduler']['active_jobs'] == 1
    exported = json.dumps(result)
    for private in ['private', 'Foreign profile', 'session_id', 'workspace_path']:
        assert private not in exported
    assert len(calls) == 3
    assert all(args[:3] == ['/local/bin/hermes', '--profile', 'progre'] for args, _ in calls)
    assert all(kwargs['timeout'] == 8 and kwargs['cwd'] == native.workspace for _, kwargs in calls)
    assert all(not kwargs.get('shell', False) for _, kwargs in calls)


def test_installation_and_board_scope_do_not_inherit_other_tasks(native, monkeypatch):
    monkeypatch.setenv('HERMES_PROFILE', 'other')
    monkeypatch.setenv('HERMES_KANBAN_DB', '/other/account.db')
    monkeypatch.setenv('HERMES_KANBAN_BOARD', 'other')
    native.config.update(factory_assignee='progre', factory_board='mesh')
    calls = []
    def run(args, **kwargs):
        calls.append((args, kwargs['env']))
        return output(args, **kwargs)
    with patch('gateway.native_factory.subprocess.run', side_effect=run):
        native_factory_status(native, 'progre')
    for args, env in calls:
        assert env['HERMES_HOME'] == native.config['runtime_home']
        assert 'HERMES_KANBAN_DB' not in env
        assert 'HERMES_PROFILE' not in env
        assert 'HERMES_KANBAN_BOARD' not in env
    kanban = next(args for args, _ in calls if args[3] == 'kanban')
    assert kanban[3:] == ['kanban', '--board', 'mesh', 'list', '--assignee', 'progre', '--json']


def test_non_hermes_and_invalid_profile_never_execute_commands(native):
    with patch('gateway.native_factory.subprocess.run') as run:
        native.kind = 'codex'
        assert native_factory_status(native, 'progre')['status'] == 'unsupported'
        native.kind = 'hermes'
        assert native_factory_status(native, '../other')['status'] == 'unavailable'
        native.config['factory_assignee'] = '--all'
        assert native_factory_status(native, 'progre')['error'] == 'invalid_native_factory_scope'
        native.config['factory_assignee'] = '../../other'
        assert native_factory_status(native, 'progre')['error'] == 'invalid_native_factory_scope'
        run.assert_not_called()


def test_mixed_runtime_observes_only_its_registered_native_member(native):
    mixed = SimpleNamespace(kind='mixed', members={'enrolled-progre': (native, 'progre')})
    with patch('gateway.native_factory.subprocess.run', side_effect=output) as run:
        result = native_factory_status(mixed, 'enrolled-progre')
        assert result['runtime_id'] == 'progre'
        assert result['enrolled_runtime_id'] == 'enrolled-progre'
        assert result['status'] == 'available'
        assert run.call_count == 3
        assert native_factory_status(mixed, 'unknown')['status'] == 'unsupported'
        assert run.call_count == 3


def test_unrecognized_or_failed_native_commands_report_partial_not_synchronized(native):
    def run(args, **kwargs):
        if args[3] == 'kanban':
            return SimpleNamespace(returncode=1, stdout='', stderr='do not export raw secrets')
        if args[-1] == '--all':
            return SimpleNamespace(returncode=0, stdout='A future incompatible format', stderr='')
        return output(args, **kwargs)
    with patch('gateway.native_factory.subprocess.run', side_effect=run):
        result = native_factory_status(native, 'progre')
    assert result['status'] == 'partial'
    assert not result['kanban']['available']
    assert not result['schedules']['available']
    assert result['scheduler']['available']
    assert 'secrets' not in json.dumps(result)


def test_timeout_has_bounded_error_and_no_retry_or_work_dispatch(native):
    with patch('gateway.native_factory.subprocess.run', side_effect=subprocess.TimeoutExpired('hermes', 8)) as run:
        result = native_factory_status(native, 'progre')
    assert result['status'] == 'unavailable'
    assert result['kanban']['error'] == 'native_status_timeout'
    assert run.call_count == 3


def test_empty_native_queue_and_stopped_scheduler_are_valid_observations(native):
    def run(args, **kwargs):
        text = '[]' if args[3] == 'kanban' else "No scheduled jobs in profile 'progre'." if args[-1] == '--all' else "✗ No scheduler is serving profile 'progre' — its cron jobs will NOT fire\n  No active jobs"
        return SimpleNamespace(returncode=0, stdout=text, stderr='')
    with patch('gateway.native_factory.subprocess.run', side_effect=run):
        result = native_factory_status(native, 'progre')
    assert result['status'] == 'available'
    assert result['kanban']['tasks'] == []
    assert result['schedules']['jobs'] == []
    assert result['scheduler']['running'] is False
    assert result['scheduler']['health'] == 'stopped'


def test_metadata_is_bounded_and_unknown_status_never_guessed(native):
    def run(args, **kwargs):
        if args[3] != 'kanban':
            return output(args, **kwargs)
        tasks = [{'id': 't_'+str(i), 'title': 'a'*300, 'assignee': 'progre', 'status': 'ready'} for i in range(250)]
        return SimpleNamespace(returncode=0, stdout=json.dumps(tasks), stderr='')
    with patch('gateway.native_factory.subprocess.run', side_effect=run):
        result = native_factory_status(native, 'progre')
    assert len(result['kanban']['tasks']) == 200
    assert result['kanban']['counts'] == {'ready': 250}
    assert result['kanban']['truncated'] is True
    assert len(result['kanban']['tasks'][0]['title']) == 240
