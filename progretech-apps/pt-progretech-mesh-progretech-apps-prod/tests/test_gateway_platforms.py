import json
import shutil
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from gateway.platforms import Platform, runtime_key
from gateway.platform_gateway import Connector
from mesh_gateways import activate, visible
from control_center.office import engine, namespace


class PlatformTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        root = self.home / '.hermes'
        root.mkdir()
        (root / 'config.yaml').write_text('model:\n  default: local-model\nmemory:\n  provider: hindsight\n')
        for name in ['progre', 'builder', 'records']:
            p = root / 'profiles' / name
            p.mkdir(parents=True)
            (p / 'config.yaml').write_text('model:\n  default: local-model\nmcp_servers:\n  shared-knowledge: {}\n')
        self.config = {'platform': 'hermes', 'workspace': str(self.home), 'prime': 'progre',
            'agent_id': 'agent-fixture', 'excluded_agents': ['records'], 'mesh': 'https://mesh.example', 'device_credential': 'test'}

    @unittest.skipUnless(shutil.which('node'), 'Native Factory board requires host Node.js')
    def test_mixed_roster_routes_exact_native_bindings_and_preserves_labels(self):
        self.enterContext(patch("gateway.platform_gateway.native_factory_status", return_value={}))
        from mesh_control_center import register_gateway_agents
        root=self.home/'.codex';root.mkdir()
        (root/'local.config.toml').write_text('model="local-coder"\n')
        cfg={**self.config,'platform':'mixed','runtimes':[
            {'id':'progre','platform':'hermes','native_id':'progre'},
            {'id':'codex-local','platform':'codex','native_id':'local'},
            {'id':'missing','platform':'hermes','native_id':'absent'}]}
        c=Connector(cfg,self.home)
        self.assertFalse(c.platform.rows['missing']['enabled'])
        self.assertEqual(c.platform.rows['codex-local']['model'],'local-coder')
        registry={c.gateway:{'id':c.gateway,'owner_id':'owner','trust_state':'verified'}}
        register_gateway_agents(c.gateway,c.roster(),registry)
        self.assertEqual(registry[c.gateway+'--codex-local']['runtime'],'Codex')
        status=c.message({'type':'factory_control_request','request_id':'status','payload':{'action':'factory.status'}})
        entry=next(r for r in status['payload']['result']['agents'] if r['id']=='codex-local')
        self.assertEqual(entry['runtime'],'codex')
        with patch.object(c.platform.members['codex-local'][0],'complete',return_value={'native':'local'}) as complete:
            self.assertEqual(c.platform.complete('codex-local',{'messages':[]}),{'native':'local'})
            complete.assert_called_once_with('local',{'messages':[]})
        with self.assertRaisesRegex(ValueError,'disabled'):c.platform.complete('missing',{'messages':[]})

    def test_harness_binding_never_bypasses_native_ownership_refusal(self):
        import subprocess
        cfg={**self.config,'platform':'harness'}
        native={'harnesses':[{'id':'session-1','name':'Worker','state':'idle','folder':str(self.home),'agent':'OpenCode'}]}
        with patch('gateway.platforms.subprocess.run',return_value=subprocess.CompletedProcess([],0,json.dumps(native),'')):
            platform=Platform(cfg,self.home);platform.discover()
        with patch('gateway.platforms.shutil.which',return_value='/bin/harness'), patch('gateway.platforms.subprocess.run',return_value=subprocess.CompletedProcess([],5,'','refused')) as run:
            with self.assertRaisesRegex(ValueError,'refused'):platform.complete('session-1',{'messages':[{'role':'user','content':'task'}]})
            self.assertEqual(run.call_count,1)
            self.assertEqual(run.call_args.args[0][1],'followup')
            self.assertEqual(run.call_args.kwargs['env']['HARNESS_AGENT_SESSION'],'mesh-native-gateway')

    def test_release_change_reconnects_but_health_failure_does_not(self):
        from io import BytesIO
        with patch('gateway.platform_gateway.urlopen', return_value=BytesIO(json.dumps(
                {'ok': True, 'service': 'progretech-mesh', 'build': 'new'}).encode())):
            self.assertTrue(Connector.release_changed('https://mesh.example', 'old'))
        with patch('gateway.platform_gateway.urlopen', side_effect=OSError('offline')):
            self.assertFalse(Connector.release_changed('https://mesh.example', 'old'))

    @unittest.skipUnless(shutil.which('node'), 'Factory board requires host Node.js')
    def test_browser_routes_share_roster_and_refresh_model_and_runtime(self):
        self.enterContext(patch("gateway.platform_gateway.native_factory_status", return_value={}))
        from flask import Flask
        from mesh_control_center import register_gateway_agents, control_relay
        from mesh_factory_control import register_factory_routes, factory_relay
        from mesh_office import register_office_routes
        c = Connector(self.config, self.home)
        gid = c.gateway
        registry = {gid: {'id': gid, 'name': 'Host', 'owner_id': 'owner',
                         'trust_state': 'verified', 'runtime': 'OpenClaw'}}
        register_gateway_agents(gid, c.roster(), registry)
        registry[gid+'--builder']['runtime'] = 'OpenClaw role'
        (self.home/'.hermes/profiles/builder/config.yaml').write_text('model:\n  default: updated-builder-model\n')
        register_gateway_agents(gid, c.roster(), registry)
        self.assertEqual(registry[gid]['runtime'], 'Hermes')
        self.assertEqual(registry[gid+'--builder']['runtime'], 'Hermes')
        self.assertEqual(registry[gid+'--builder']['model'], 'updated-builder-model')
        def send(agent, message):
            reply = c.message(message)
            relay = factory_relay if reply['type'] == 'factory_control_response' else control_relay
            self.assertTrue(relay.resolve(agent, reply))
            return True, None
        app = Flask(__name__)
        register_factory_routes(app, lambda f: f, lambda: 'owner', registry, {gid: True}, send)
        register_office_routes(app, lambda f: f, lambda: 'owner', registry, {gid: True}, send)
        client = app.test_client()
        self.assertEqual(client.get('/api/factory/gateways').json['gateways'][0]['id'], gid)
        response = client.get('/api/agents/'+gid+'/factory')
        self.assertEqual(response.status_code, 200)
        agents = response.json['result']['agents']
        self.assertEqual(sum(a['controller'] for a in agents), 1)
        self.assertEqual(next(a for a in agents if a['runtime_id']=='builder')['model'], 'updated-builder-model')
        response = client.post('/api/agents/'+gid+'/office', json={'operation':'snapshot','args':{}},
                               headers={'Origin':'http://localhost'})
        self.assertEqual(response.status_code, 200)
        snapshot = response.json['result']['snapshot']
        self.assertTrue(snapshot['runtimeReady'])
        self.assertEqual({a['runtime_id'] for a in snapshot['agents']}, {a['runtime_id'] for a in agents})

    @unittest.skipUnless(shutil.which('node'), 'Factory board requires host Node.js')
    def test_board_readiness_follows_selected_native_director_admission(self):
        connector=Connector(self.config,self.home)
        gateway=connector.gateway
        connector.runtime.busy.add('progre')
        snapshot=connector.control(gateway,'factory.office',{'operation':'snapshot','args':{}})['snapshot']
        self.assertFalse(snapshot['nativeRuntimeReady'])
        self.assertFalse(snapshot['runtimeReady'])
        self.assertEqual(snapshot['nativeAdmissionReason'],'mesh_agent_busy')
        connector.runtime.busy.clear()
        snapshot=connector.control(gateway,'factory.office',{'operation':'snapshot','args':{}})['snapshot']
        self.assertTrue(snapshot['nativeRuntimeReady'])

    @unittest.skipUnless(shutil.which('node'), 'Factory board requires host Node.js')
    def test_future_native_activity_queues_without_starting_and_resumes_after_refresh(self):
        from datetime import datetime,timedelta,timezone
        connector=Connector(self.config,self.home)
        gateway=connector.gateway
        task=connector.control(gateway,'factory.office',{'operation':'task.create','args':{
            'title':'Later activity','description':'Explicit owner schedule','assignee':'','dependsOn':[],'needsApproval':False}})['result']['id']
        due=(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat()
        with patch('control_center.office_native._schedule') as scheduler:
            result=connector.control(gateway,'factory.office',{'operation':'task.schedule','args':{'id':task,'at':due}})
            scheduler.assert_called_once()
            connector.refresh()
            self.assertGreaterEqual(scheduler.call_count,2)
        saved=next(t for t in result['snapshot']['tasks'] if t['id']==task)
        self.assertTrue(saved['queued']);self.assertFalse(saved['running'])
        with patch('control_center.office_native._schedule'):
            queued=connector.control(gateway,'factory.office',{'operation':'run','args':{'id':task}})
        self.assertEqual(queued['state'],'scheduled')
        self.assertFalse(connector.runtime.busy)

    def test_discovers_all_profiles_without_private_context_and_denies_excluded(self):
        platform = Platform(self.config, self.home)
        rows = platform.discover()
        self.assertEqual({r['runtime_id'] for r in rows}, {'default', 'progre', 'builder', 'records'})
        self.assertTrue(platform.rows['builder']['rag_available'])
        self.assertEqual(platform.rows['default']['memory_provider'], 'hindsight')
        with self.assertRaisesRegex(ValueError, 'disabled'):
            platform.complete('records', {'messages': []})

    def test_cli_uses_native_profile_stdin_and_no_permission_bypass(self):
        platform = Platform(self.config, self.home)
        platform.discover()
        with patch('gateway.platforms.shutil.which', return_value='/bin/hermes'), patch('gateway.platforms.subprocess.run') as run:
            run.return_value = __import__('subprocess').CompletedProcess([], 0, 'actual reply', '')
            result = platform.complete('builder', {'messages': [{'role': 'user', 'content': 'secret task'}]})
            self.assertEqual(result['choices'][0]['message']['content'], 'actual reply')
            command = run.call_args.args[0]
            self.assertEqual(command[command.index('--profile') + 1], 'builder')
            self.assertNotIn('secret task', command)
            self.assertNotIn('--yolo', command)
            self.assertIn('secret task', run.call_args.kwargs['input'])

    def test_api_models_bind_exact_model_and_do_not_follow_cloud_target_urls(self):
        platform = Platform({**self.config, 'platform': 'openai'}, self.home)
        with patch.object(platform, 'api', return_value={'data': [{'id': 'llama/model:latest'}]}):
            rows = platform.discover()
        runtime = rows[0]['runtime_id']
        with patch.object(platform, 'api', return_value={'choices': [{'message': {'content': 'ok'}}]}) as api:
            platform.complete(runtime, {'model': 'other-model', 'messages': []})
            self.assertEqual(api.call_args.args[1]['model'], 'llama/model:latest')
        for endpoint in ['http://remote.example/v1', 'https://user:secret@host/v1', 'file:///etc', 'https://host/v1?token=secret']:
            platform.config['endpoint'] = endpoint
            with self.assertRaisesRegex(ValueError, 'endpoint_required'):
                platform.api('/models')

    @unittest.skipUnless(shutil.which('node'), 'Factory board requires host Node.js')
    def test_prime_is_initial_scrum_master_and_change_survives_refresh(self):
        connector = Connector(self.config, self.home)
        office = namespace('progre', 'agent-fixture')
        snapshot = engine(self.home, office, 'snapshot')['snapshot']
        prime = next(r for r in snapshot['agents'] if r['isScrumMaster'])
        self.assertEqual(prime['runtime_id'], 'progre')
        worker = next(r for r in snapshot['agents'] if r.get('runtime_id') == 'builder')
        connector.control('agent-fixture', 'factory.office', {'operation': 'orchestrator.set', 'args': {'id': worker['id']}})
        roster = connector.roster()
        self.assertTrue(next(r for r in roster['agents'] if r['runtime_id'] == 'builder')['is_orchestrator'])
        self.assertFalse(roster['host']['is_orchestrator'])
        disabled = next(r for r in snapshot['agents'] if r.get('runtime_id') == 'records')
        with self.assertRaisesRegex(ValueError, 'enabled_runtime'):
            connector.control('agent-fixture', 'factory.office', {'operation': 'orchestrator.set', 'args': {'id': disabled['id']}})

    @unittest.skipUnless(shutil.which('node'), 'Factory board requires host Node.js')
    def test_prime_roster_crosses_server_boundary_with_its_model_and_runtime(self):
        from mesh_control_center import register_gateway_agents
        connector = Connector(self.config, self.home)
        registry = {'agent-fixture': {'id': 'agent-fixture', 'owner_id': 'owner', 'trust_state': 'verified'}}
        self.assertTrue(register_gateway_agents('agent-fixture', connector.roster(), registry))
        self.assertEqual(registry['agent-fixture']['runtime_id'], 'progre')
        self.assertEqual(registry['agent-fixture']['model'], 'local-model')
        self.assertTrue(registry['agent-fixture']['is_orchestrator'])
        self.assertNotIn('agent-fixture--progre', registry)
        self.assertIn('agent-fixture--builder', registry)

    @unittest.skipUnless(shutil.which('node'), 'Factory board requires host Node.js')
    def test_ide_relay_and_factory_use_bound_runtime_and_return_real_receipts(self):
        connector = Connector(self.config, self.home)
        completion = {'id': 'test', 'object': 'chat.completion', 'model': 'local-model',
            'choices': [{'index': 0, 'message': {'role': 'assistant', 'content': '{"action":"complete","text":"fixture checked","evidence":"synthetic assertion"}'}, 'finish_reason': 'stop'}]}
        with patch.object(connector.platform, 'complete', return_value=completion) as invoke:
            reply = connector.message({'type': 'ide_chat_request', 'request_id': 'test',
                'payload': {'target': {'agent_id': 'agent-fixture--builder', 'runtime_id': 'builder'},
                    'openai': {'model': 'agent-fixture--builder', 'messages': [{'role': 'user', 'content': 'test'}]}}})
            self.assertTrue(reply['payload']['ok'])
            self.assertEqual(invoke.call_args.args[0], 'builder')
            created = connector.control('agent-fixture', 'factory.office', {'operation': 'task.create',
                'args': {'title': 'Synthetic check', 'description': 'No side effects', 'assignee': '', 'dependsOn': [], 'needsApproval': False}})
            task = created['result']['id']
            connector.control('agent-fixture', 'factory.office', {'operation': 'run', 'args': {'id': task}})
            for _ in range(40):
                snapshot = engine(self.home, namespace('progre', 'agent-fixture'), 'snapshot')['snapshot']
                current = next(t for t in snapshot['tasks'] if t['id'] == task)
                if current['status'] == 'done':
                    break
                time.sleep(.2)
            self.assertEqual(current['status'], 'done')
        wrong = connector.message({'type': 'ide_chat_request', 'request_id': 'bad', 'payload':
            {'target': {'agent_id': 'foreign', 'runtime_id': 'builder'}, 'openai': {}}})
        self.assertFalse(wrong['payload']['ok'])


class GatewaySelectionTests(unittest.TestCase):
    def test_multiple_owner_gateways_preserve_existing_connections(self):
        from unittest.mock import Mock
        old = Mock()
        rows = {'old': {'id': 'old', 'owner_id': 'owner', 'gateway_active': True},
                'new': {'id': 'new', 'owner_id': 'owner', 'gateway_activation_pending': True},
                'foreign': {'id': 'foreign', 'owner_id': 'other', 'gateway_active': True},
                'old--worker': {'id': 'old--worker', 'control_center_gateway': 'old'}}
        sockets = {'old': old, 'foreign': Mock()}
        activate(rows, sockets, 'new')
        old.close.assert_not_called()
        self.assertIn('foreign', sockets)
        self.assertTrue(visible(rows['old--worker'], rows))
        activate(rows, sockets, 'old')
        activate(rows, sockets, 'new')
        self.assertTrue(rows['new']['gateway_active'])


def test_codex_relay_uses_final_answer_without_progress_commentary(tmp_path,monkeypatch):
    from types import SimpleNamespace
    from gateway.platforms import Platform
    root=tmp_path/'.codex';root.mkdir();(root/'config.toml').write_text('model = "native-codex-model"\n')
    platform=Platform({'platform':'codex','workspace':str(tmp_path),'native_id':'default'},tmp_path)
    platform.discover()
    final='{"action":"complete","text":"actual result","evidence":"checked native receipt"}'
    events=[{'type':'item.completed','item':{'type':'agent_message','text':'I will check the scheduled task.'}},
            {'type':'item.completed','item':{'type':'command_execution','output':'observed clock'}},
            {'type':'item.completed','item':{'type':'agent_message','text':final}}]
    monkeypatch.setattr('gateway.platforms.shutil.which',lambda *a,**kw:'/qualified/codex')
    monkeypatch.setattr('gateway.platforms.subprocess.run',lambda *a,**kw:SimpleNamespace(returncode=0,stdout='\n'.join(json.dumps(e) for e in events),stderr=''))
    result=platform.complete('default',{'messages':[{'role':'user','content':'Verify scheduled delivery'}]})
    assert result['choices'][0]['message']['content']==final

def test_remote_openclaw_and_models_without_inference(tmp_path):
    (tmp_path/'.claude').mkdir()
    (tmp_path/'.claude/settings.json').write_text('{"model":"opus"}')
    platform = Platform({'workspace':str(tmp_path), 'platform':'mixed', 'runtimes':[
        dict(id='remote', platform='openclaw', native_id='worker', ssh_host='peer', model='local/model'),
        dict(id='other', platform='hermes', native_id='default', ssh_host='second', model='route'),
        dict(id='claude', platform='claude', native_id='default')]}, tmp_path)
    with patch('gateway.platforms.subprocess.run') as run, patch('gateway.platforms.shutil.which', return_value='/bin/cli'), patch.dict('os.environ', {'ANTHROPIC_MODEL':''}):
        assert [r['model'] for r in platform.discover()] == ['local/model','route','opus']
        assert Connector.message(None, {'type':'heartbeat_request'}) == {'type':'heartbeat','payload':{'state':'online'}}
        run.assert_not_called()
        run.return_value.returncode = 0
        run.return_value.stdout = '{"result":{"payloads":[{"text":"reply"}]}}'
        answer = platform.complete('remote', {'messages':[{'role':'user','content':'private prompt'}]})
        assert answer['choices'][0]['message']['content'] == 'reply'
        argv = run.call_args.args[0]
        assert argv[-2] == 'peer' and 'openclaw agent --agent worker ' in argv[-1]
        assert 'private prompt' not in str(argv) and 'private prompt' in run.call_args.kwargs['input']
