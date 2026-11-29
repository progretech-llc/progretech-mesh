"""Read-only observations of one enrolled native Hermes profile's factory.

Mesh office tasks remain Mesh-owned; these observations never claim, import,
reschedule or complete native tasks. Only allowlisted metadata crosses Mesh.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

_MAX_ROWS = 200
_MAX_OUTPUT = 2 * 1024 * 1024
_NAME = re.compile(r'[A-Za-z0-9_][A-Za-z0-9_-]{0,49}')
_ANSI = re.compile(r'\x1b\[[0-?]*[ -/]*[@-~]')
_STATES = {'archived', 'blocked', 'done', 'ready', 'review', 'running', 'scheduled', 'todo', 'triage'}


def _safe(value, length=160):
    return ''.join(ch for ch in str(value or '') if ch.isprintable())[:length]


def _read(exe, profile, args, workspace, env):
    try:
        result = subprocess.run([exe, '--profile', profile, *args], cwd=workspace,
            env=env, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=8)
    except subprocess.TimeoutExpired:
        return None, 'native_status_timeout'
    except (OSError, subprocess.SubprocessError):
        return None, 'native_status_unavailable'
    if result.returncode:
        return None, 'native_command_unsupported_or_unavailable'
    if len(result.stdout.encode('utf-8')) > _MAX_OUTPUT:
        return None, 'native_status_too_large'
    return _ANSI.sub('', result.stdout), None


def _kanban(text, assignee):
    rows = json.loads(text)
    if not isinstance(rows, list):
        raise ValueError('native_kanban_format_unavailable')
    tasks = []
    counts = {}
    for row in rows:
        if (not isinstance(row, dict) or row.get('assignee') != assignee
                or not isinstance(row.get('id'), str) or row.get('status') not in _STATES):
            continue
        state = row['status']
        counts[state] = counts.get(state, 0) + 1
        if len(tasks) < _MAX_ROWS:
            task = {key: _safe(row.get(key), 240 if key == 'title' else 80)
                    for key in ('id', 'title', 'status', 'assignee')}
            task.update({key: row[key] for key in ('priority', 'created_at', 'started_at', 'completed_at')
                         if type(row.get(key)) in {int, float}})
            tasks.append(task)
    return {'available': True, 'source': 'hermes kanban list', 'assignee': assignee,
            'tasks': tasks, 'counts': counts, 'truncated': sum(counts.values()) > len(tasks)}


def _schedules(text):
    jobs = []
    current = None
    for line in text.splitlines():
        match = re.fullmatch(r'\s{2}([A-Za-z0-9_-]{1,128})\s+\[(active|paused|disabled|completed|failed|running)\]\s*', line)
        if match:
            current = {'id': match[1], 'state': match[2]}
            jobs.append(current)
        elif current:
            match = re.fullmatch(r'\s+(Name|Schedule|Next run|Timezone):\s*(.*)', line)
            if match:
                current[{'Name': 'name', 'Schedule': 'schedule', 'Next run': 'next_run', 'Timezone': 'timezone'}[match[1]]] = _safe(match[2], 240)
    if not jobs and 'No scheduled jobs' not in text:
        raise ValueError('native_schedule_format_unavailable')
    return {'available': True, 'source': 'hermes cron list',
            'jobs': jobs[:_MAX_ROWS], 'truncated': len(jobs) > _MAX_ROWS}


def _scheduler(text):
    running = None
    health = 'unknown'
    if re.search(r'No scheduler is serving|Gateway is not running|Gateway not running', text, re.I):
        running, health = False, 'stopped'
    elif 'STALLED' in text:
        running, health = True, 'stalled'
    elif 'has not reported a heartbeat' in text:
        running, health = True, 'heartbeat_unavailable'
    elif 'STALE code' in text:
        running, health = True, 'stale_runtime'
    elif 'Gateway is running' in text:
        running, health = True, 'running'
    elif 'Cron provider:' in text and 'managed scheduler' in text:
        health = 'external_scheduler_configured'
    data = {'available': running is not None or health != 'unknown', 'source': 'hermes cron status',
            'running': running, 'health': health}
    match = re.search(r'(\d+) active job\(s\)', text)
    if match:
        data['active_jobs'] = int(match[1])
    elif 'No active jobs' in text:
        data['active_jobs'] = 0
    match = re.search(r'Next run:\s*(\S+)', text)
    if match:
        data['next_run'] = _safe(match[1], 80)
    data['overdue'] = 'OVERDUE' in text
    if not data['available']:
        data['error'] = 'native_scheduler_format_unavailable'
    return data


def native_factory_status(platform, runtime):
    """Observe exactly the locally configured profile behind an enrolled agent."""
    result = {'schema': 'mesh-native-factory-v1', 'runtime_id': runtime,
              'platform': platform.kind, 'read_only': True,
              'sync_mode': 'observed_native', 'mesh_office_sync': 'separate',
              'observed_at': datetime.now(timezone.utc).isoformat(), 'status': 'unsupported'}
    if platform.kind == 'mixed':
        member = platform.members.get(runtime)
        if member:
            observed = native_factory_status(*member)
            return {**observed, 'enrolled_runtime_id': runtime}
        return result
    if platform.kind != 'hermes':
        return result
    if not isinstance(runtime, str) or not _NAME.fullmatch(runtime) or runtime not in platform.rows:
        return {**result, 'status': 'unavailable', 'error': 'native_profile_binding_required'}
    assignee = platform.config.get('factory_assignee', runtime)
    board = platform.config.get('factory_board')
    if not isinstance(assignee, str) or not _NAME.fullmatch(assignee) or (board is not None and (not isinstance(board, str) or not _NAME.fullmatch(board))):
        return {**result, 'status': 'unavailable', 'error': 'invalid_native_factory_scope'}
    exe = shutil.which('hermes') or shutil.which('hermes', path=str(platform.home / '.local/bin'))
    if not exe:
        return {**result, 'status': 'unavailable', 'error': 'native_executable_unavailable'}
    env = dict(os.environ)
    # The enrolled installation and explicit board own the lookup scope. Never
    # inherit another task's temporary Kanban database or profile selection.
    for key in ('HERMES_PROFILE', 'HERMES_KANBAN_DB', 'HERMES_KANBAN_BOARD'):
        env.pop(key, None)
    env['HERMES_HOME'] = str(Path(platform.config.get('runtime_home', platform.home / '.hermes')).expanduser())
    env['NO_COLOR'] = '1'
    kanban = ['kanban', *(['--board', board] if board else []), 'list', '--assignee', assignee, '--json']
    commands = {'kanban': kanban, 'schedules': ['cron', 'list', '--all'], 'scheduler': ['cron', 'status']}
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = {key: pool.submit(_read, exe, runtime, args, platform.workspace, env)
                   for key, args in commands.items()}
        for key, future in futures.items():
            text, error = future.result()
            if error:
                result[key] = {'available': False, 'error': error}
                continue
            try:
                result[key] = _kanban(text, assignee) if key == 'kanban' else _schedules(text) if key == 'schedules' else _scheduler(text)
            except (ValueError, TypeError, KeyError):
                result[key] = {'available': False, 'error': 'native_status_format_unavailable'}
    available = sum(result[key]['available'] for key in commands)
    result['status'] = 'available' if available == 3 else 'partial' if available else 'unavailable'
    return result
