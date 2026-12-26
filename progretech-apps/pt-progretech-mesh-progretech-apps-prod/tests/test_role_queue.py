from control_center.office import engine, validate_office
from mesh_owner_access import fleet_owner_id


def test_bound_shared_login(monkeypatch):
    monkeypatch.setenv('MESH_OWNER_UID_BINDINGS','{"alias":"owner"}')
    assert fleet_owner_id(dict(id='alias',auth_source='progretech-shared')) == 'owner'
    assert fleet_owner_id(dict(id='other',auth_source='progretech-shared')) == 'other'


def test_role_survives_sync_and_queue_waits_for_approval(tmp_path):
    def call(op, **args):
        if op in ('role.set','task.create','task.approve'):
            validate_office(dict(operation=op,args=args))
        return engine(tmp_path,'test',op,args)
    rows=[dict(runtime_id='one',name='One',role='Native')]
    call('runtime.sync',agents=rows,host_runtime='one')
    call('role.set',id='orchestrator',role='Reviewer',goal='Check evidence and report gaps')
    actor=call('runtime.sync',agents=rows,host_runtime='one')['snapshot']['agents'][0]
    assert actor['role']=='Reviewer' and actor['goal'].startswith('Check')
    card=call('task.create',title='Check',description='Review',assignee='',dependsOn=[],needsApproval=True,autoQueue=True)['snapshot']['tasks'][0]
    assert not card['queued']
    ready=call('task.approve',id=card['id'],answer='Approved',autoQueue=True)
    assert ready['snapshot']['tasks'][0]['queued']
    assert call('begin',id=card['id'],native=True)['result']['agents'][0]['role']=='Reviewer'


def test_switch_during_work_preserves_running_assignment(tmp_path):
    def call(op, **args):
        return engine(tmp_path,'handoff',op,args)
    rows=[dict(runtime_id=n,name=n,role=n) for n in ('one','two')]
    call('runtime.sync',agents=rows,host_runtime='one')
    task=call('task.create',title='Work',description='',assignee='',dependsOn=[],needsApproval=False)['result']
    call('begin',id=task['id'],native=True)
    snapshot=call('orchestrator.set',id='runtime-two')['snapshot']
    assert snapshot['orchestratorId']=='runtime-two'
    assert snapshot['tasks'][0]['coordinator']=='orchestrator'
    assert snapshot['tasks'][0]['assignee']=='orchestrator'
