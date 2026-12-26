"""Account relay discovery and routing across independently enrolled hosts."""
import hashlib
import hmac
import json
from unittest.mock import patch

import pytest
import main


@pytest.fixture
def account_fleet(monkeypatch):
    registry = {
        'host-lyra': {'id': 'host-lyra', 'name': 'Lyra', 'owner_id': 'owner-a',
                      'runtime_id': 'main', 'trust_state': 'verified', 'transport': 'connected'},
        'host-mak': {'id': 'host-mak', 'name': 'Mak', 'owner_id': 'owner-a',
                     'runtime_id': 'main', 'trust_state': 'verified', 'transport': 'connected'},
        'host-other': {'id': 'host-other', 'name': 'Progre', 'owner_id': 'owner-b',
                       'runtime_id': 'main', 'trust_state': 'verified', 'transport': 'connected'},
    }
    monkeypatch.setattr(main, 'DEV_AGENT_REGISTRY', registry)
    monkeypatch.setattr(main, 'GATEWAY_SOCKETS', {key: object() for key in registry})
    monkeypatch.setattr(main, 'IDE_PENDING', {})
    monkeypatch.setattr(main, 'ide_token_secret', lambda: b'synthetic-account-test-secret')
    monkeypatch.setenv('MESH_PUBLIC_ORIGIN', 'http://localhost')
    monkeypatch.setitem(main.app.config, 'PROGRETECH_SECURITY_ENFORCED', False)
    client = main.app.test_client()
    with client.session_transaction() as session:
        session['mesh_user'] = {'id': 'owner-a', 'display_name': 'Owner A'}
    return client, registry


def mint(client, path='/api/account/ide/token'):
    result = client.post(path, json={}, headers={'Origin': 'http://localhost'})
    assert result.status_code == 201, result.json
    assert result.json['scope'] == 'account'
    return result.json


def auth(issued):
    return {'Authorization': 'Bearer ' + issued['api_key']}


def test_copy_from_any_agent_or_account_exposes_entire_owned_fleet(account_fleet):
    client, registry = account_fleet
    expected = {'host-lyra', 'host-mak', 'lyra', 'mak'}
    for path in ['/api/account/ide/token', '/api/ide/token',
                 '/api/agents/host-lyra/ide/token', '/api/agents/host-mak/ide/token']:
        issued = mint(client, path)
        assert set(issued['models']) == expected
        assert issued['base_url'] == 'http://localhost/v1'
        assert {row['id'] for row in client.get('/v1/models', headers=auth(issued)).json['data']} == expected
    assert client.post('/api/agents/host-other/ide/token', headers={'Origin': 'http://localhost'}).status_code == 404


def test_account_copy_requires_session_and_same_origin_and_empty_body(account_fleet):
    client, _ = account_fleet
    assert client.post('/api/account/ide/token').status_code == 403
    assert client.post('/api/account/ide/token', headers={'Origin': 'https://foreign.invalid'}).status_code == 403
    assert client.post('/api/account/ide/token', json={'owner_id': 'owner-b'}, headers={'Origin': 'http://localhost'}).status_code == 400
    assert client.post('/api/account/ide/token', json={'permanent': 'true'}, headers={'Origin': 'http://localhost'}).status_code == 400
    assert client.post('/api/account/ide/token', data='{bad', content_type='application/json', headers={'Origin': 'http://localhost'}).status_code == 400
    with client.session_transaction() as session:
        session.clear()
    assert client.post('/api/account/ide/token', headers={'Origin': 'http://localhost'}).status_code == 401


def test_permanent_account_key_does_not_expire_and_default_still_does(account_fleet):
    client, _ = account_fleet
    regular = mint(client)
    permanent = client.post('/api/account/ide/token', json={'permanent': True},
                            headers={'Origin': 'http://localhost'}).json
    assert regular['permanent'] is False and type(regular['expires_at']) is int
    assert permanent['permanent'] is True and permanent['expires_at'] is None
    assert 'accountRelayPermanent' in client.get('/').get_data(as_text=True)
    with patch.object(main, 'unix_now', return_value=regular['expires_at'] + 1):
        assert client.get('/v1/models', headers=auth(regular)).status_code == 401
        assert client.get('/v1/models', headers=auth(permanent)).status_code == 200


def test_account_catalog_tracks_enrollment_removal_and_excludes_unsafe_roles(account_fleet):
    client, registry = account_fleet
    issued = mint(client)
    registry['host-progre'] = {'id': 'host-progre', 'name': 'Progre', 'runtime_id': 'main',
        'owner_id': 'owner-a', 'trust_state': 'verified', 'transport': 'not-connected'}
    assert 'progre' in client.get('/v1/models', headers=auth(issued)).json['data'][-1]['id']
    del registry['host-lyra']
    registry['host-mak']['office_archived'] = True
    routes = main.account_ide_routes('owner-a')
    assert set(routes) == {'host-progre', 'progre'}
    assert client.get('/v1/models', headers=auth(issued)).status_code == 200
    with patch.object(main, 'send_gateway_message') as send:
        for model in ['lyra', 'mak', 'host-other']:
            result = client.post('/v1/chat/completions', headers=auth(issued), json={
                'model': model, 'messages': [{'role': 'user', 'content': 'Synthetic'}]})
            assert result.status_code == 400
        offline = client.post('/v1/chat/completions', headers=auth(issued), json={
            'model': 'progre', 'messages': [{'role': 'user', 'content': 'Synthetic'}]})
    assert offline.status_code == 503
    send.assert_not_called()


def test_account_routes_exact_requested_host_and_separates_native_sessions(account_fleet):
    client, registry = account_fleet
    issued = mint(client)
    calls = []
    def send(gateway, message):
        calls.append((gateway, message['payload']))
        response = {'request_id': message['request_id'], 'payload': {'ok': True,
            'completion': {'choices': [{'message': {'role': 'assistant', 'content': gateway}, 'finish_reason': 'stop'}]}}}
        assert not main.resolve_ide_pending('host-other', response)
        assert main.resolve_ide_pending(gateway, response)
        return True, None
    with patch.object(main, 'send_gateway_message', side_effect=send):
        for model in ['lyra', 'mak', 'host-lyra']:
            result = client.post('/v1/chat/completions', headers=auth(issued), json={
                'model': model, 'messages': [{'role': 'user', 'content': 'Synthetic'}], 'user': 'same-client'})
            assert result.status_code == 200, result.json
            assert result.json['model'] == model
    assert [gateway for gateway, _ in calls] == ['host-lyra', 'host-mak', 'host-lyra']
    assert calls[0][1]['target'] == {'agent_id': 'host-lyra', 'gateway_id': 'host-lyra', 'runtime_id': 'main'}
    assert calls[0][1]['openai']['user'] == calls[2][1]['openai']['user']
    assert calls[0][1]['openai']['user'] != calls[1][1]['openai']['user']
    assert not main.IDE_PENDING


def test_display_alias_collision_cannot_redirect_canonical_agent(account_fleet):
    _, registry = account_fleet
    registry['host-mak']['name'] = 'Lyra'
    assert 'lyra' not in main.account_ide_routes('owner-a')
    registry['host-mak']['name'] = 'host-lyra'
    assert main.account_ide_routes('owner-a')['host-lyra']['agent_id'] == 'host-lyra'


def test_offline_durable_enrolled_role_is_discoverable_without_live_roster(account_fleet):
    client, registry = account_fleet
    registry['host-mak'].update(transport='not-connected', identified_agents=[])
    registry['host-mak--engineer'] = {'id': 'host-mak--engineer', 'name': 'Engineer',
        'owner_id': 'owner-a', 'trust_state': 'verified', 'gateway_enrollment': True,
        'control_center_gateway': 'host-mak', 'runtime_id': 'engineer'}
    issued = mint(client)
    assert 'engineer' in issued['models']
    registry['host-mak']['transport'] = 'connected'
    assert 'engineer' not in main.account_ide_routes('owner-a')


def test_legacy_agent_scoped_token_still_scopes_discovery(account_fleet):
    client, _ = account_fleet
    token = main.issue_ide_token('owner-a', 'host-lyra')['token']
    result = client.get('/v1/models', headers={'Authorization': 'Bearer ' + token})
    assert [row['id'] for row in result.json['data']] == ['host-lyra']


def test_account_security_version_and_locked_status_revoke_machine_key(account_fleet, monkeypatch):
    client, _ = account_fleet
    monkeypatch.setitem(main.app.config, 'PROGRETECH_SECURITY_ENFORCED', True)
    state = {'sub': 'subject-a', 'status': 'active', 'session_version': 7, 'billing_hold': False}
    monkeypatch.setitem(main.app.config, 'PROGRETECH_SECURITY_STATUS_FETCH', lambda subject: dict(state))
    with client.session_transaction() as session:
        session['mesh_user'] = {'id': 'owner-a', 'progretech_user_id': 'subject-a', 'session_version': 7}
    issued = mint(client)
    permanent = client.post('/api/account/ide/token', json={'permanent': True},
                            headers={'Origin': 'http://localhost'}).json
    # API clients do not need a browser session; account controls still apply.
    with client.session_transaction() as session:
        session.clear()
    assert client.get('/v1/models', headers=auth(issued)).status_code == 200
    assert client.get('/v1/models', headers=auth(permanent)).status_code == 200
    state['session_version'] = 8
    assert client.get('/v1/models', headers=auth(issued)).status_code == 401
    assert client.get('/v1/models', headers=auth(permanent)).status_code == 401
    state.update(session_version=7, status='locked')
    assert client.get('/v1/models', headers=auth(issued)).status_code == 401


def test_signed_malformed_account_token_is_rejected_without_500(account_fleet):
    client, _ = account_fleet
    for payload in [{'scope': 'mesh-account-ide', 'v': 1, 'expires_at': True},
                    {'scope': 'mesh-account-ide', 'v': 1, 'permanent': True, 'expires_at': main.unix_now()+99,
                     'owner_id': 'owner-a', 'jti': 'x'},
                    {'scope': 'mesh-account-ide', 'v': 1, 'expires_at': main.unix_now()+99, 'owner_id': [], 'jti': 'x'}]:
        encoded = main._b64url_encode(json.dumps(payload).encode())
        signature = hmac.new(main.ide_token_secret(), encoded.encode(), hashlib.sha256).hexdigest()
        assert client.get('/v1/models', headers={'Authorization': f'Bearer PTMIDE1.{encoded}.{signature}'}).status_code == 401


def test_role_removed_during_native_turn_does_not_deliver_completion(account_fleet):
    client, registry = account_fleet
    issued = mint(client)
    def send(gateway, message):
        registry.pop(gateway)
        main.resolve_ide_pending(gateway, {'request_id': message['request_id'], 'payload': {'ok': True,
            'completion': {'choices': []}}})
        return True, None
    with patch.object(main, 'send_gateway_message', side_effect=send):
        result = client.post('/v1/chat/completions', headers=auth(issued), json={
            'model': 'lyra', 'messages': [{'role': 'user', 'content': 'Synthetic'}]})
    assert result.status_code == 502


def test_owner_transfer_during_turn_never_delivers_another_accounts_response(account_fleet):
    client, registry = account_fleet
    issued = mint(client)
    def send(gateway, message):
        registry[gateway]['owner_id'] = 'owner-b'
        main.resolve_ide_pending(gateway, {'request_id': message['request_id'], 'payload': {'ok': True,
            'completion': {'choices': [{'message': {'role': 'assistant', 'content': 'must not deliver'}}]}}})
        return True, None
    with patch.object(main, 'send_gateway_message', side_effect=send):
        result = client.post('/v1/chat/completions', headers=auth(issued), json={
            'model': 'lyra', 'messages': [{'role': 'user', 'content': 'Synthetic'}]})
    assert result.status_code == 502
    assert b'must not deliver' not in result.data


def test_dispatched_target_must_still_match_the_authorized_binding(account_fleet):
    _, registry = account_fleet
    with patch.object(main, 'send_gateway_message') as send:
        ok, reason, _ = main.dispatch_ide_chat('host-lyra', {'model': 'host-lyra'},
            owner_id='owner-b', target_binding={'agent_id': 'host-lyra', 'gateway_id': 'host-lyra', 'runtime_id': 'main'})
        assert not ok and reason == 'ide_owner_mismatch'
        ok, reason, _ = main.dispatch_ide_chat('host-lyra', {'model': 'host-lyra'},
            owner_id='owner-a', target_binding={'agent_id': 'host-lyra', 'gateway_id': 'host-lyra', 'runtime_id': 'replacement'})
        assert not ok and reason == 'ide_role_binding_invalid'
    send.assert_not_called()


def test_slow_stream_keeps_connection_alive(account_fleet):
    import time
    client, _ = account_fleet
    issued = mint(client)

    def slow(agent, body, **kwargs):
        assert 'stream_options' not in body
        time.sleep(1.2)
        return True, 'ok', {'payload': {'completion': {'choices': [
            {'message': {'content': 'agent response'}}]}}}

    with patch.object(main, 'dispatch_ide_chat', side_effect=slow):
        result = client.post('/v1/chat/completions', headers=auth(issued), json={
            'model':'lyra', 'messages':[{'role':'user','content':'check'}],
            'stream':True, 'stream_options':{'include_usage':True}})
        assert result.status_code == 200
        assert result.data.startswith(b': waiting for agent')
        assert b'agent response' in result.data and result.data.endswith(b'data: [DONE]\n\n')
