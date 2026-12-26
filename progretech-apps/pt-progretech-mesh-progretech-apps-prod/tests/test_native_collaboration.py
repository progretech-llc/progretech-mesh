import io
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from gateway.platform_gateway import Connector


class NativeCollaborationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.home=Path(self.temp.name)
        for name in ['editor_9','reviewer_9']:
            root=self.home/'.hermes/profiles'/name;root.mkdir(parents=True)
            (root/'config.yaml').write_text('model:\n  default: native-model\n')
        self.config={'platform':'hermes','workspace':str(self.home),'prime':'editor_9',
                     'agent_id':'customer-gateway','excluded_agents':['default'],'mesh':'https://mesh.example','device_credential':'fixture'}
        self.connector=Connector(self.config,self.home)
        self.gateway=self.connector.gateway
        self.worker=self.gateway+'--reviewer_9'

    def test_native_chatter_uses_enrolled_custom_runtime_names_and_exact_namespace(self):
        c=self.connector;h=c.conversations;calls=[]
        with patch('gateway.native_collaboration.os.getloadavg',return_value=(0,0,0)):
            h.dispatch(self.gateway,'chatter.configure',{'enabled':True,'tab_id':'a'*32,'floor_encounters':True})
            with self.assertRaisesRegex(ValueError,'invalid_chatter_pair'):
                h.dispatch(self.gateway,'chatter.pair',{'a':self.gateway,'b':'another-gateway--reviewer_9','topic':'Review'})
            h.dispatch(self.gateway,'chatter.pair',{'a':self.gateway,'b':self.worker,'topic':'Review an idea'})
            def chat(agent,text,**kwargs):
                calls.append((agent,text))
                ident=str(len(calls))*32
                c.runtime.jobs[ident]={'agent_id':agent,'job_id':ident,'done':True,
                    'result':{'reply':'A bounded discussion response.'}}
                return {'job_id':ident}
            with patch.object(c.runtime,'chat',side_effect=chat):
                for _ in range(6):
                    for row in h.data['chatter']['conversations']:row['approach_until']=0
                    h.chatter_tick()
            row=h.data['chatter']['conversations'][0]
            self.assertEqual(row['state'],'complete')
            self.assertEqual([a for a,_ in calls],[self.gateway,self.worker])
            self.assertTrue(all('do not execute changes' in text for _,text in calls))
            self.assertFalse(any('Hindsight' in text for _,text in calls))
            h.dispatch(self.gateway,'chatter.configure',{'enabled':False,'tab_id':'a'*32})
            h.chatter_tick();self.assertEqual(len(calls),2)
            self.assertFalse((self.home/'.progretech-mesh/artifact-handoffs.json').exists())

    def test_mesh_conversation_history_survives_restart_and_new_thread_keeps_prior_history(self):
        c=self.connector;seen=[]
        def complete(runtime,body):
            seen.append(body['messages'])
            return {'choices':[{'message':{'content':'Native reply'}}]}
        with patch.object(c.platform,'complete',side_effect=complete):
            c.control(self.gateway,'communication.chat',{'text':'First message'})
            c.control(self.gateway,'communication.chat',{'text':'Follow-up'})
        self.assertEqual([m['content'] for m in seen[1]],['First message','Native reply','Follow-up'])
        history=c.control(self.gateway,'communication.get',{})['conversation']
        self.assertEqual(len(history['events']),4)
        self.assertEqual(c.control(self.worker,'communication.get',{})['conversation']['events'],[])
        restarted=Connector(self.config,self.home)
        self.assertEqual(len(restarted.control(self.gateway,'communication.get',{})['conversation']['events']),4)
        restarted.control(self.gateway,'communication.new',{})
        with patch.object(restarted.platform,'complete',side_effect=complete):
            restarted.control(self.gateway,'communication.chat',{'text':'Fresh topic'})
        self.assertEqual([m['content'] for m in seen[-1]],['Fresh topic'])
        self.assertEqual(len(restarted.control(self.gateway,'communication.get',{})['conversation']['events']),6)

    def test_queued_native_job_blocks_new_conversation_and_chatter_admission(self):
        c=self.connector
        c.runtime.jobs['pending']={'agent_id':self.gateway,'job_id':'pending','done':False}
        self.assertFalse(c.runtime.chat_admission(self.gateway)['available'])
        with self.assertRaisesRegex(ValueError,'mesh_agent_busy'):
            c.control(self.gateway,'communication.new',{})

    def test_group_response_preserves_exact_enrolled_child_identity_and_history(self):
        c=self.connector
        completion={'choices':[{'message':{'content':'Child replied'}}]}
        with patch.object(c.platform,'complete',return_value=completion) as invoke:
            response=c.message({'type':'message_request','request_id':'group-id','payload':{
                'target_agent_id':self.worker,'room':'group','text':'For the enrolled specialist'}})
        self.assertEqual(invoke.call_args.args[0],'reviewer_9')
        self.assertEqual(response['payload']['target_agent_id'],self.worker)
        self.assertEqual(response['payload']['request_id'],'group-id')
        self.assertEqual(response['payload']['room'],'group')
        self.assertEqual(len(c.control(self.worker,'communication.get',{})['conversation']['events']),2)
        self.assertEqual(c.control(self.gateway,'communication.get',{})['conversation']['events'],[])

    def test_factory_job_preserves_full_mission_instructions_without_polluting_human_chat(self):
        c=self.connector;calls=[]
        def complete(runtime,body):
            calls.append((runtime,body))
            return {'choices':[{'message':{'content':'{"action":"complete","text":"done","evidence":"observed"}'}}]}
        with patch.object(c.platform,'complete',side_effect=complete):
            job=c.runtime.chat(self.worker,'FULL MISSION: task ID, role, approval and response schema',owner_text='Owner brief',mission=True)
            for _ in range(100):
                if c.runtime.get(self.worker,job['job_id'])['done']:break
                time.sleep(.01)
        self.assertTrue(c.runtime.get(self.worker,job['job_id'])['done'])
        self.assertEqual(calls[0][0],'reviewer_9')
        self.assertEqual(calls[0][1]['messages'][0]['content'],'FULL MISSION: task ID, role, approval and response schema')
        self.assertEqual(c.control(self.worker,'communication.get',{})['conversation']['events'],[])

    def test_preflight_is_inventory_only_and_never_resumes_queued_work(self):
        from gateway.platform_gateway import main
        config_file=self.home/'connector.json';config_file.write_text(json.dumps(self.config))
        before={str(p):p.read_bytes() for p in (self.home/'.progretech-mesh').rglob('*') if p.is_file()}
        with patch('sys.argv',['platform_gateway','--config',str(config_file),'--check']), \
             patch('pathlib.Path.home',return_value=self.home), \
             patch('gateway.platform_gateway.Connector',side_effect=AssertionError('preflight started the connector')), \
             patch('sys.stdout',new_callable=io.StringIO) as output:
            main()
        self.assertTrue(json.loads(output.getvalue())['ok'])
        after={str(p):p.read_bytes() for p in (self.home/'.progretech-mesh').rglob('*') if p.is_file()}
        self.assertEqual(before,after)
