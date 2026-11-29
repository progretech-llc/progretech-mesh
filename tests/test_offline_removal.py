import tempfile
from pathlib import Path
from unittest.mock import patch
from flask import Flask
from mesh_account_store import AccountStore
from mesh_removal import REMOVED_AGENT_IDS, remove_owned_agent
from mesh_control_center import register_gateway_agents


def test_offline_removal_persists_and_blocks_roster_recreation():
    REMOVED_AGENT_IDS.clear()
    with tempfile.TemporaryDirectory() as temp:
        db=Path(temp)/'accounts.db'
        store=AccountStore('sqlite',db)
        registry={'host':{'id':'host','owner_id':'owner','trust_state':'verified'},
                  'host--child':{'id':'host--child','owner_id':'owner','control_center_gateway':'host','gateway_linked':True}}
        store.save(registry)
        app=Flask(__name__);app.extensions['mesh_account_store']=store
        with app.app_context():
            assert remove_owned_agent('host--child','other',registry,{}) is None
            assert remove_owned_agent('host--child','owner',registry,{})['id']=='host--child'
        assert register_gateway_agents('host',{'agents':[{'id':'host--child','name':'Child','runtime_id':'child'}]},registry)
        assert 'host--child' not in registry
        fresh={};restart=AccountStore('sqlite',db);restart.restore(fresh)
        assert 'host--child' not in fresh
        assert 'host--child' in restart.removed
        assert 'host--child' in fresh['host']['removed_agents']
    REMOVED_AGENT_IDS.clear()


def test_host_removal_revokes_children_but_preserves_other_owners():
    REMOVED_AGENT_IDS.clear()
    app=Flask(__name__)
    registry={'a':{'id':'a','owner_id':'owner'},'a--b':{'id':'a--b','owner_id':'owner','control_center_gateway':'a'},'c':{'id':'c','owner_id':'other'}}
    with app.app_context():
        assert len(remove_owned_agent('a','owner',registry,{})['ids'])==2
    assert set(registry)=={'c'}
    assert REMOVED_AGENT_IDS=={'a','a--b'}
    REMOVED_AGENT_IDS.clear()


def test_multiple_gateways_remain_connected():
    from mesh_gateways import activate
    registry={key:{'id':key,'owner_id':'owner','gateway_active':True} for key in ('a','b')}
    sockets={'a':object(),'b':object()}
    activate(registry,sockets,'b')
    assert set(sockets)=={'a','b'}
    assert registry['a']['gateway_active'] is True


def test_remove_office_ui_never_disables_or_hides_based_on_gateway_or_orchestrator():
    source=(Path(__file__).parents[1]/'static/js/app.js').read_text()
    assert '<button data-office-remove="${escapeHtml(agent.id)}">Remove from office</button>' in source
    assert "removal?'/management':'/office'" in source
    assert "{action:'enrollment.remove',args:{}}" in source


def test_dead_transport_cleanup_cannot_block_or_fail_removal():
    import threading,time
    REMOVED_AGENT_IDS.clear()
    app=Flask(__name__);entered=threading.Event();release=threading.Event()
    class BrokenTransport:
        def close(self):
            entered.set();release.wait(1)
            raise ValueError('transport is already unusable')
    registry={'a':{'id':'a','owner_id':'owner'}};sockets={'a':BrokenTransport()}
    try:
        start=time.monotonic()
        with app.app_context():result=remove_owned_agent('a','owner',registry,sockets)
        assert time.monotonic()-start < .5
        assert result['id']=='a' and not registry and not sockets
        assert entered.wait(1)
        assert 'a' in REMOVED_AGENT_IDS
    finally:
        release.set();REMOVED_AGENT_IDS.clear()
