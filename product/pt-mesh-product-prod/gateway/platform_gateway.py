"""Outbound Mesh connector for native CLI profiles and OpenAI-compatible APIs."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import logging
from pathlib import Path
import secrets
import threading
import time
from types import SimpleNamespace
from urllib.parse import quote, urlsplit
from urllib.request import urlopen

import websocket

from gateway.platforms import Platform, runtime_key
from gateway.native_factory import native_factory_status
from gateway.platform_release import installed
from control_center.office import engine, namespace, validate_office, dispatch_native_mission
from control_center.office_identity import project, synchronize


class Runtime:
    def __init__(self, platform, bindings):
        self.platform, self.bindings = platform, bindings
        self.jobs, self.busy = {}, set()
        self.lock = threading.RLock()
        self.inference=threading.Lock()
        self.pool = ThreadPoolExecutor(max_workers=4)

    def participant_busy(self, agent, ident=None):
        with self.lock:
            runtime=self.bindings.get(agent)
            return runtime in self.busy or any(not row.get('done') and self.bindings.get(row.get('agent_id'))==runtime
                and (ident is None or (row.get('job_id')!=ident and row.get('background')!=ident)) for row in self.jobs.values())

    def chat_admission(self, agent):
        row = self.platform.rows.get(self.bindings.get(agent), {})
        enabled=bool(row.get('enabled'))
        busy=self.participant_busy(agent)
        return {'available': enabled and not busy,
                'reason': 'runtime_agent_disabled_or_unavailable' if not enabled else 'mesh_agent_busy' if busy else 'ready'}

    def complete(self, agent, body):
        runtime = self.bindings.get(agent)
        if not runtime:
            raise ValueError('runtime_binding_required')
        with self.lock:
            if runtime in self.busy:
                raise ValueError('mesh_agent_busy')
            self.busy.add(runtime)
        try:
            return self.platform.complete(runtime, body)
        finally:
            with self.lock:
                self.busy.discard(runtime)

    def chat(self, agent, text, **kwargs):
        if not self.chat_admission(agent)['available']:
            raise ValueError('mesh_agent_busy')
        ident = secrets.token_hex(16)
        with self.lock:
            # Bound completed receipts; active work is never evicted.
            for key in list(self.jobs):
                if self.jobs[key].get('done') and len(self.jobs) >= 128:
                    del self.jobs[key]
            if len(self.jobs) >= 128:
                raise ValueError('mesh_jobs_full')
            self.jobs[ident] = {'agent_id': agent, 'job_id': ident, 'done': False, 'state': 'running','background':kwargs.get('background')}
        def run():
            try:
                guard=kwargs.get('admission')
                if guard:guard(ident)
                if self.jobs[ident].get('cancel_requested'):raise ValueError('mesh_chatter_cancelled')
                # Factory coordination requires the full bounded mission prompt.
                # Keep it out of the independent human conversation transcript.
                if kwargs.get('mission'):
                    result = self.complete(agent, {'messages': [{'role': 'user', 'content': text}]})
                elif 'owner_text' in kwargs:
                    result = self.converse(agent, kwargs['owner_text'])
                else:
                    result = self.complete(agent, {'messages': [{'role': 'user', 'content': text}]})
                reply = result['choices'][0]['message'].get('content')
                if not isinstance(reply, str):
                    raise ValueError('runtime_returned_no_text')
                receipt = {'result': {'reply': reply}, 'state': 'completed'}
            except Exception as exc:
                # Runtime stderr, endpoint URLs and credentials remain on the host.
                logging.exception('Native task failed')
                receipt = {'error': str(exc) if isinstance(exc, ValueError) else 'runtime_execution_failed', 'state': 'failed'}
            with self.lock:
                self.jobs[ident].update(done=True, **receipt)
        self.pool.submit(run)
        return {'job_id': ident, 'state': 'running'}

    def converse(self, agent, text):
        history=self.history
        thread=history.thread(agent)
        messages=history.messages(agent,thread)+[{'role':'user','content':text}]
        history.append(agent,thread,'user',text)
        try:
            completion=self.complete(agent,{'messages':messages})
            history.append(agent,thread,'assistant',completion['choices'][0]['message'].get('content',''))
            return completion
        except Exception:
            history.append(agent,thread,'status','Native turn did not complete. Check activity before sending again; no automatic retry was sent.')
            raise

    def chat_sleeping(self, agent):
        return not bool(self.platform.rows.get(self.bindings.get(agent),{}).get('enabled'))

    def cancel_background(self, background):
        # Native work already admitted keeps its own cancellation semantics.
        # Stop further background turns; never replay an uncertain native call.
        with self.lock:
            for row in self.jobs.values():
                if row.get('background')==background and not row.get('done'):
                    row['cancel_requested']=True

    def sync_gateway_status(self):
        return None

    def get(self, agent, ident):
        with self.lock:
            row = self.jobs.get(ident)
            if not row or row['agent_id'] != agent:
                raise ValueError('runtime_job_unavailable')
            return dict(row)


class Connector:
    def __init__(self, config, home=None, config_file=None):
        self.config_file = Path(config_file) if config_file else None
        self.config = config
        self.home = Path(home or Path.home())
        self.gateway = config['agent_id']
        if not __import__('re').fullmatch(r'[A-Za-z0-9_-]{1,48}', self.gateway):
            raise ValueError('invalid_gateway_id')
        self.platform = Platform(config, self.home)
        self.prime = runtime_key(config['prime'])
        self.provider = SimpleNamespace(bindings={})
        self.runtime = Runtime(self.platform, self.provider.bindings)
        self.lock = threading.RLock()
        self.refresh()
        from gateway.native_collaboration import NativeConversations
        self.conversations=NativeConversations(self.provider,self.home,self.runtime,self.gateway)
        from gateway.native_history import NativeHistory
        self.runtime.history=NativeHistory(self.home,self.gateway)

    def refresh(self):
        if self.config_file:
            latest = json.loads(self.config_file.read_text())
            if any(latest.get(k) != self.config.get(k) for k in ('agent_id', 'mesh', 'device_credential', 'prime')):
                raise ValueError('native_gateway_identity_change_requires_restart')
            if latest != self.config:
                self.config = latest
                self.platform = Platform(latest, self.home)
                self.runtime.platform = self.platform
        rows = self.platform.discover()
        if self.prime not in self.platform.rows or not self.platform.rows[self.prime]['enabled']:
            raise ValueError('enabled_prime_agent_required')
        # Match Mesh's existing long-ID child namespace exactly.
        for row in rows:
            rid = row['runtime_id']
            suffix = rid if __import__('re').fullmatch(r'[A-Za-z0-9_-]{1,28}', rid) else 'role_' + hashlib.sha256(rid.encode()).hexdigest()[:24]
            row['id'] = self.gateway if rid == self.prime else self.gateway + '--' + suffix
        bindings = {r['id']: r['runtime_id'] for r in rows}
        self.provider.bindings.clear()
        self.provider.bindings.update(bindings)
        self.provider.role_names={row['runtime_id']:row['name'] for row in rows}
        self.provider.native_collaboration=True
        snapshot = synchronize(self.home, self.prime, self.gateway, rows)
        self.rows = project(snapshot, rows, self.gateway, self.prime)
        if any(t.get('queued') for t in snapshot.get('tasks', [])):
            from control_center.office_native import _schedule
            _schedule(self.home, self.prime, self.gateway, self.provider, self.runtime)
        return snapshot

    def roster(self):
        with self.lock:
            self.refresh()
            rows = []
            for row in self.rows:
                enabled = row.get('enabled', False)
                native = row.get('native_state')
                state = 'working' if self.runtime.participant_busy(row['id']) else native if enabled and native in {'working','idle','needs-input','starting','installing'} else 'idle' if enabled and not native else 'unknown' if enabled else 'paused'
                rows.append({**row, 'state': state,
                    'activity': {'state': state, 'source': 'mesh-owned-jobs'},
                    'mesh_runtime': {'model': row.get('model', ''), 'sleeping': not enabled,
                        'controls_available': False, 'chat_available':enabled and not self.runtime.participant_busy(row['id']),
                        'scheduler':'native','scope': 'Mesh-owned jobs; external sessions unobserved'}})
            return {'agents': rows,
                    'host': next(r for r in rows if r['id'] == self.gateway), 'platform': self.platform.kind,
                    'integration': {'fingerprint': installed(Path(__file__).resolve().parents[1])}}

    def control(self, agent, action, args):
        if agent not in self.provider.bindings:
            raise ValueError('runtime_binding_required')
        row = self.platform.rows[self.provider.bindings[agent]]
        if action in {'agent.get', 'profile.get'}:
            return {'profile': {'role': row['role'], 'models': [row['model']], 'permissions': [],
                'workstation': 'yes', 'stack': 'custom', 'voice': {'provider': 'piper', 'voice': 'current', 'pitch': 0}},
                'discovered': row, 'capabilities': ['models.list', 'host.system', 'runtime.status', 'factory.office']}
        if action == 'models.list':
            return {'models': [{'name': row['model']}]}
        if action in {'host.system', 'host.overview', 'orchestration.status'}:
            return {'platform': row.get('platform', self.platform.kind), 'roster_mode': self.platform.kind, 'agents': list(self.platform.rows.values()), 'gateway': self.gateway,
                    'native_factory': native_factory_status(self.platform, self.provider.bindings[agent])}
        if action == 'skills.list':
            return {'external_dirs': row.get('skills', []), 'managed_by': row.get('platform', self.platform.kind)}
        if action == 'context.read':
            return {'text':'','author':None,'updated_at':None,'scope':'Native agent memory stays in its own harness; no shared context is configured.'}
        if action == 'runtime.snapshot':
            if args.get('kind') not in {'task','terminal'}:raise ValueError('invalid_snapshot_kind')
            native=native_factory_status(self.platform,self.provider.bindings[agent])
            lines=['Scope: Mesh-owned jobs and read-only native factory status; external terminal output is not attached.',
                   'Runtime: '+self.provider.bindings[agent],
                   'Native work: '+('busy' if self.runtime.participant_busy(agent) else 'no Mesh request in progress')]+[
                   str(t.get('id',''))+' · '+str(t.get('status','unknown'))+' · '+str(t.get('title',''))
                   for t in native.get('kanban',{}).get('tasks',[])[:20]]
            return {'lines':lines,'native_factory':native,'scope':'observed-native-metadata'}
        if action == 'runtime.status':
            return {'sleeping': not row['enabled'], 'model': row['model'], 'controls_available': False,
                    'chat_available':bool(row['enabled']) and not self.runtime.participant_busy(agent), 'scheduler':'native',
                    'busy': self.runtime.participant_busy(agent)}
        if action == 'communication.get':
            runtime=self.provider.bindings[agent]
            return {'conversation':self.runtime.history.history(agent),'settings':{'role':runtime,'model':'default','enabled':bool(row.get('enabled'))},
                    'roles':[runtime],'models':['default'],'runtime_id':runtime}
        if action == 'communication.new':
            if self.runtime.participant_busy(agent):raise ValueError('mesh_agent_busy')
            return self.runtime.history.new(agent)
        if action == 'communication.save':
            if args.get('role')!=self.provider.bindings[agent] or args.get('model')!='default':
                raise ValueError('communication_selection_unavailable')
            return {'saved':True,'scope':'native-runtime','settings':{'role':args['role'],'model':'default','enabled':bool(row.get('enabled'))}}
        if action == 'communication.start':
            return self.runtime.chat(agent, args['text'],owner_text=args['text'])
        if action == 'communication.chat':
            completion = self.runtime.converse(agent,args['text'])
            return {'reply': completion['choices'][0]['message']['content']}
        if action == 'communication.job':
            return self.runtime.get(agent, args['job_id'])
        if action.startswith('handoff.') or action.startswith('chatter.'):
            if action not in {'handoff.list','chatter.configure','chatter.history','chatter.pair','chatter.group','chatter.topic','chatter.encounter'}:
                raise ValueError('capability_unavailable')
            result=self.conversations.dispatch(self.gateway,action,args)
            if action=='chatter.configure' and args.get('enabled'):self.conversations.start()
            return result
        if action == 'factory.office':
            validate_office(args)
            with self.lock:
                self.refresh()
                if args['operation'] == 'workday.control':
                    raise ValueError('capability_unavailable')
                if args['operation'] == 'orchestrator.set':
                    snapshot = engine(self.home, namespace(self.prime, self.gateway), 'snapshot')['snapshot']
                    target = next((a for a in snapshot['agents'] if a['id'] == args['args']['id']), {})
                    if not self.platform.rows.get(target.get('runtime_id'), {}).get('enabled'):
                        raise ValueError('enabled_runtime_agent_required')
                if args['operation'] == 'run':
                    return dispatch_native_mission(self.home, self.prime, args['args']['id'], self.gateway, self.provider, self.runtime)
                body = dict(args['args'])
                result = engine(self.home, namespace(self.prime, self.gateway), args['operation'], body)
                result['snapshot']['autoQueueSupported'] = True
                if (body.get('autoQueue') or args['operation']=='task.schedule') and any(t.get('queued') for t in result['snapshot']['tasks']):
                    from control_center.office_native import _schedule
                    _schedule(self.home, self.prime, self.gateway, self.provider, self.runtime)
                snapshot=result['snapshot']
                director=next((a for a in snapshot.get('agents', []) if a.get('isDirector')), {})
                binding=next((aid for aid,rid in self.provider.bindings.items() if rid==director.get('runtime_id')), None)
                admission=self.runtime.chat_admission(binding)
                snapshot.update(nativeRuntimeBound=bool(binding), nativeRuntimeReady=admission['available'],
                    runtimeReady=admission['available'], runtimeMode=self.platform.kind, nativeAdmissionReason=admission['reason'])
                return result
        raise ValueError('capability_unavailable')

    def message(self, message):
        kind, payload = message.get('type'), message.get('payload', {})
        ident = message.get('request_id')
        if kind == 'factory_control_request':
            try:
                action = payload.get('action')
                if action == 'factory.status':
                    self.roster()
                    result = {'agents': [{**r, 'id': r['runtime_id'], 'runtime': r.get('platform', self.platform.kind),
                        'controller': r.get('is_orchestrator', False),
                        'workspace_ready': bool(r.get('enabled')), 'hardware_status': 'Selected gateway'}
                        for r in self.rows if r.get('runtime_id')],
                        'capabilities': ['host.system', 'host.overview', 'models.list', 'skills.list', 'orchestration.status'],
                        'providers': {self.platform.kind: {'available': True}},
                        'native_factory': native_factory_status(self.platform, self.prime),
                        'timestamp': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}
                else:
                    result = self.control(self.gateway, action, payload.get('args', {}))
                body = {'ok': True, 'result': result}
            except Exception as exc:
                body = {'ok': False, 'error': str(exc) if isinstance(exc, ValueError) else 'host_action_failed'}
            return {'type': 'factory_control_response', 'request_id': ident, 'payload': body}
        if kind == 'control_center_request':
            try:
                result = self.control(payload.get('agent_id'), payload.get('action'), payload.get('args', {}))
                body = {'ok': True, 'result': result}
            except Exception as exc:
                logging.exception('Mesh control request failed')
                body = {'ok': False, 'error': str(exc) if isinstance(exc, ValueError) else 'host_action_failed'}
            return {'type': 'control_center_response', 'request_id': ident, 'payload': body}
        if kind == 'ide_chat_request':
            try:
                target = payload.get('target', {})
                agent = target.get('agent_id', self.gateway)
                if target.get('runtime_id') and self.provider.bindings.get(agent) != target['runtime_id']:
                    raise ValueError('runtime_binding_required')
                completion = self.runtime.complete(agent, payload['openai'])
                completion['model'] = payload['openai']['model']
                body = {'ok': True, 'completion': completion}
            except Exception as exc:
                logging.exception('IDE request failed')
                body = {'ok': False, 'error': str(exc) if isinstance(exc, ValueError) else 'runtime_execution_failed'}
            return {'type': 'ide_chat_response', 'request_id': ident, 'payload': body}
        if kind == 'message_request':
            target = payload.get('target_agent_id') or payload.get('agent_id') or self.gateway
            try:
                text = payload['text']
                if text.startswith('/agent '):
                    _, runtime, text = text.split(' ', 2)
                    target = next((aid for aid, rid in self.provider.bindings.items() if rid == runtime), None)
                    if not target:
                        raise ValueError('runtime_binding_required')
                result = self.runtime.converse(target,text)
                text, error = result['choices'][0]['message']['content'], None
            except Exception:
                logging.exception('Agent message failed')
                text, error = 'The runtime could not complete this request. Check its configuration.', 'runtime_execution_failed'
            return {'type': 'message_response', 'message': text,
                    'payload': {'request_id': ident, 'target_agent_id': target, 'room': payload.get('room', 'direct'), 'runtime_error': error}}

    def run(self):
        origin = self.config['mesh'].rstrip('/')
        u = urlsplit(origin)
        if u.scheme != 'https' or not u.netloc or u.path or u.query or u.fragment or u.username or u.password:
            raise ValueError('mesh_https_origin_required')
        url = 'wss://' + u.netloc + '/ws/gateway/' + self.gateway + '?credential=' + quote(self.config['device_credential'])
        send_lock = threading.Lock()
        with ThreadPoolExecutor(max_workers=8) as pool:
            while True:
                try:
                    ws = websocket.create_connection(url, timeout=25, enable_multithread=True)
                    paired = json.loads(ws.recv())
                    if paired.get('type') != 'paired':
                        raise ValueError('gateway_pairing_failed')
                    logging.info('Mesh gateway connected to build %s', paired.get('build_id', 'unknown'))
                    ws.settimeout(1)
                    def send(value, socket=ws):
                        with send_lock:
                            socket.send(json.dumps(value))
                    def handle(message, sender=send):
                        result = self.message(message)
                        if result:
                            sender(result)
                    next_roster = 0
                    next_release_check = 0
                    while True:
                        if time.monotonic() >= next_release_check:
                            next_release_check = time.monotonic() + 30
                            if self.release_changed(origin, paired.get('build_id')):
                                logging.info('Mesh release changed; reconnecting gateway')
                                break
                        if time.monotonic() >= next_roster:
                            send({'type': 'control_center_roster', 'payload': self.roster()})
                            send({'type': 'heartbeat', 'payload': {'state': 'online', 'runtime': {'hermes': 'Hermes', 'opencode': 'OpenCode', 'openwebui': 'OpenWebUI', 'openai': 'OpenAI-compatible', 'codex': 'Codex', 'claude': 'Claude', 'openclaw': 'OpenClaw', 'harness': 'Harness', 'mixed': 'Mixed native tools'}[self.platform.kind],
                                'task': 'Gateway connected', 'phase': 'Native platform ready'}})
                            next_roster = time.monotonic() + 10
                        try:
                            raw = ws.recv()
                        except websocket.WebSocketTimeoutException:
                            continue
                        if not raw:
                            break
                        pool.submit(handle, json.loads(raw))
                except (OSError, ValueError, websocket.WebSocketException):
                    logging.warning('Mesh connection unavailable; retrying in 10 seconds')
                finally:
                    if 'ws' in locals():
                        ws.close()
                time.sleep(10)

    @staticmethod
    def release_changed(origin, connected_build):
        # WebSockets can outlive a Cloud Run rollout; HTTP then reaches a new process.
        if not connected_build:
            return False
        try:
            with urlopen(origin + '/healthz', timeout=5) as response:
                health = json.loads(response.read(8192))
            return bool(health.get('ok') and health.get('service') == 'progretech-mesh'
                        and health.get('build') and health['build'] != connected_build)
        except (OSError, ValueError):
            return False


def main():
    logging.basicConfig(level=logging.INFO, format='%(levelname)s: %(message)s')
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', type=Path, required=True)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    config = json.loads(args.config.read_text())
    if args.check:
        # Qualification must never resume queued work or reset chat consent.
        from gateway.native_collaboration import NativeConversations
        from gateway.native_history import NativeHistory
        if not __import__('re').fullmatch(r'[A-Za-z0-9_-]{1,48}', str(config.get('agent_id', ''))):
            raise ValueError('invalid_gateway_id')
        platform = Platform(config)
        rows = platform.discover()
        prime = runtime_key(config['prime'])
        if not platform.rows.get(prime, {}).get('enabled'):
            raise ValueError('enabled_prime_agent_required')
        print(json.dumps({'ok': True, 'platform': platform.kind, 'agents': rows}))
        return
    Connector(config, config_file=args.config).run()


if __name__ == '__main__':
    main()
