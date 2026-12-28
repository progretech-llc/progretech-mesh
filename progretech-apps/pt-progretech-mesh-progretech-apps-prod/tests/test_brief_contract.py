"""Anonymous brief resources and the signed Factory boundary."""
import pytest

import main
from offline.app import create_app as create_desktop


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setenv('DEV_SEED_AGENTS','0')
    monkeypatch.setenv('MESH_ACCOUNT_STORE','memory')
    monkeypatch.setenv('MESH_LOCAL_CONTROL_CENTER','0')
    application=main.create_app()
    application.config.update(TESTING=True)
    return application


@pytest.mark.parametrize(('mode','dev','button'),[
    ('progretech-shared',False,'Sign in with ProgreTech'),
    ('firebase-email-link',False,'data-email-submit'),
    ('development',True,'/login/dev'),
    ('locked',False,'Sign-in is unavailable')
])
def test_entry_keeps_login_and_consent(app,monkeypatch,mode,dev,button):
    app.config['DEV_AUTH_ENABLED']=dev
    monkeypatch.setattr(main,'production_auth_mode',lambda:mode)
    c=app.test_client()
    login=c.get('/login')
    assert login.status_code==200
    assert button in login.text
    assert '/static/js/brief-install.js' in login.text and '/static/brief.html' in login.text
    assert '/static/analytics/analytics-consent.js' in login.text
    assert 'analytics-frame.html' not in login.text
    assert c.get('/').location.startswith('/login')
    assert c.get('/factory').location.startswith('/login')
    assert c.get('/api/status').status_code==401


def test_public_assets_are_account_independent(app):
    c=app.test_client()
    paths=['/static/brief.html','/static/css/brief.css','/static/js/brief-install.js',
           '/static/js/brief-editor.mjs','/static/js/brief-model.mjs','/manifest.webmanifest',
           '/static/icons/icon-192.png','/static/icons/icon-512.png']
    guest={p:c.get(p).data for p in paths}
    with c.session_transaction() as s:
        s['mesh_user']={'id':'private-user','display_name':'Private test name','auth_source':'local-development'}
    for path in paths:
        response=c.get(path)
        assert response.status_code==200 and response.data==guest[path],path
        assert 'Set-Cookie' not in response.headers
        assert b'private-user' not in response.data and b'Private test name' not in response.data
        if path.endswith(('.js','.mjs')):
            assert 'javascript' in response.mimetype
    html=guest['/static/brief.html']
    assert b"connect-src 'none'" in html and b"form-action 'none'" in html
    assert b'analytics' not in html and b'/api/' not in html
    assert c.get('/login').location=='/'
    assert 'id="brief-source"' in c.get('/factory').text
    assert 'id="brief-source"' not in html.decode()
    assert c.get('/api/status').headers['Cache-Control']=='no-store'
    assert c.get('/manifest.webmanifest').json['start_url']=='/'


def test_desktop_keeps_its_local_board(tmp_path):
    desktop=create_desktop(tmp_path,'temporary-cookie',include_starter=False)
    c=desktop.test_client()
    c.set_cookie('mesh_local','temporary-cookie',domain='127.0.0.1')
    response=c.get('/factory',base_url='http://127.0.0.1:19291')
    assert response.status_code==200
    assert 'id="missionForm"' in response.text
    assert 'brief-import' not in response.text and 'brief-source' not in response.text
