import json
from unittest.mock import patch
import pytest
import main

@pytest.fixture
def fleet(monkeypatch):
    rows={
        'host-a':{'id':'host-a','owner_id':'owner','name':'Lyra','trust_state':'verified'},
        'host-b':{'id':'host-b','owner_id':'owner','name':'Progre','trust_state':'verified'},
        'host-b--codex':{'id':'host-b--codex','name':'Codex','owner_id':'owner','control_center_gateway':'host-b','trust_state':'verified'},
        'foreign':{'id':'foreign','name':'Foreign','owner_id':'other','trust_state':'verified'}}
    monkeypatch.setattr(main,'DEV_AGENT_REGISTRY',rows)
    monkeypatch.setattr(main,'EVENT_BUFFERS',{})
    client=main.app.test_client()
    with client.session_transaction() as s:s['mesh_user']={'id':'owner','display_name':'Owner'}
    return client,rows


def test_cross_host_group_targets_exact_enrolled_agents_and_deduplicates(fleet):
    client,rows=fleet
    with patch('main.send_gateway_message',return_value=(True,None)) as send:
        r=client.post('/api/rooms/group/message',json={'text':'hello','agent_ids':['host-a','host-b--codex','host-b--codex','foreign']},headers={'Origin':'http://localhost'})
    assert r.status_code==200 and r.json['delivered']==2 and r.json['attempted']==3
    assert [c.args[0] for c in send.call_args_list]==['host-a','host-b']
    assert send.call_args_list[1].args[1]['payload']['target_agent_id']=='host-b--codex'


def test_group_rejects_cross_site_and_unbounded_ids(fleet):
    client,_=fleet
    with patch('main.send_gateway_message') as send:
        assert client.post('/api/rooms/group/message',json={'text':'hello','agent_ids':['host-a']}).status_code==403
        assert client.post('/api/rooms/group/message',json={'text':'hello','agent_ids':['host-a']*17},headers={'Origin':'http://localhost'}).status_code==400
        send.assert_not_called()


def test_child_reply_is_attributed_only_to_its_actual_host(fleet):
    _,rows=fleet
    message={'type':'message_response','message':'Codex answer','payload':{'target_agent_id':'host-b--codex','room':'group'}}
    with patch('main.broadcast_to_clients'):
        main.update_from_gateway('host-b',message)
        assert main.EVENT_BUFFERS['host-b--codex'][-1]['message']=='Codex answer'
        main.EVENT_BUFFERS.clear()
        main.update_from_gateway('host-a',message)
        assert not main.EVENT_BUFFERS
