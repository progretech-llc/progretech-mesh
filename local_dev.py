"""Isolated local Mesh development; installed gateways remain opt-in in main.py."""
import argparse
import os
from pathlib import Path
import secrets


def create_app(installed_host=False):
    root = Path(os.environ.get('XDG_DATA_HOME', Path.home()/'.local/share'))/'progretech/development'/Path(__file__).resolve().parent.name
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    # A separate process profile never inherits cloud login or installed fleet state.
    os.environ.update(APP_ENV='development', MESH_ENVIRONMENT='development',
        MESH_AUTH_MODE='development', MESH_AGENT_IDENTITY_MODE='development',
        MESH_DEPLOYMENT_TIER='development', DEV_AUTH_ENABLED='1', DEV_SEED_AGENTS='1',
        MESH_ACCOUNT_STORE='sqlite', MESH_ACCOUNT_DB=str(root/'accounts.sqlite3'),
        MESH_CAPABILITY_REGISTRY_PATH=str(root/'capabilities.json'),
        MESH_LOCAL_CONTROL_CENTER='1' if installed_host else '0', TRUST_PROXY_HEADERS='0',
        MESH_OWNER_UID_BINDINGS='{}',
        MESH_PUBLIC_ORIGIN='http://127.0.0.1:'+os.environ.get('PORT', '6286'),
        PROGRETECH_SECURITY_ENFORCED='0', SECRET_KEY=secrets.token_hex(32))
    for key in list(os.environ):
        if key.startswith('MESH_FIREBASE_'):
            os.environ.pop(key)
    from main import app
    app.config['SESSION_COOKIE_NAME'] = 'pt_dev_mesh_hosted'
    @app.before_request
    def loopback_only():
        from flask import request, jsonify
        if request.path.startswith(('/auth/progretech/', '/api/auth/firebase/')):
            return jsonify(ok=False, error='development_uses_local_login'), 409
        if request.remote_addr not in {'127.0.0.1', '::1'} or request.host.split(':')[0] not in {'127.0.0.1', 'localhost'}:
            return jsonify(ok=False, error='loopback_required'), 403
    return app


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=int(os.environ.get('PORT','6286')))
    parser.add_argument('--installed-host', action='store_true', help='Use the existing authenticated loopback workstation gateway; actions affect that host.')
    args = parser.parse_args()
    os.environ['PORT'] = str(args.port)
    print('Local development: installed workstation connected.' if args.installed_host else 'Local development: synthetic gateways are disconnected. Use --installed-host for the existing loopback gateway.', flush=True)
    create_app(args.installed_host).run(host='127.0.0.1', port=args.port, debug=False, load_dotenv=False)
