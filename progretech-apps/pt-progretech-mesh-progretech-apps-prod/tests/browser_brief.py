"""Cold PWA launch and offline brief handed to a real, disposable Factory ledger."""
import argparse
import json
import logging
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

CACHE = 'progretech-mesh-shell-v31-intake-brief'
BRIEF = '/static/brief.html'


def checks(page, args, name):
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'), name
    if args.output:
        page.screenshot(path=args.output/(name+'.png'),full_page=True)
    if args.axe:
        page.evaluate(args.axe.read_text())
        found=page.evaluate("""async()=> (await axe.run(document)).violations
          .filter(v=>['serious','critical'].includes(v.impact))
          .map(v=>[v.id,v.nodes.slice(0,4).map(n=>n.target)])""")
        assert not found, (name,found)
    print('PASS reflow and optional axe',name,flush=True)


def public_only(page):
    caches=page.evaluate("""async()=>Promise.all((await window.caches.keys())
       .filter(k=>k.startsWith('progretech-mesh-shell-')).map(async key=>[key,
       (await (await window.caches.open(key)).keys()).map(r=>new URL(r.url).pathname).sort()]))""")
    expected=[BRIEF,'/static/css/brief.css','/static/js/brief-editor.mjs','/static/js/brief-model.mjs',
              '/static/js/brief-install.js','/manifest.webmanifest','/static/icons/icon-192.png','/static/icons/icon-512.png']
    assert caches==[[CACHE,sorted(expected)]],caches


def download(page):
    with page.expect_download() as event:
        page.locator('#save').press('Enter')
    return event.value.path().read_bytes()


def file(page,selector,data):
    page.set_input_files(selector,dict(name="mesh-brief.json", mimeType="application/json",buffer=data))


def workflow(pw,root,base,args,operations):
    errors,requests,outside=[],[],[]
    profile=str(root/'profile')
    def start(offline=False, small=False):
        ctx=pw.chromium.launch_persistent_context(profile,headless=True,offline=offline,reduced_motion='reduce',
             viewport={'width':390,'height':844} if small else {'width':1380,'height':910})
        ctx.set_default_timeout(7000)
        page=ctx.pages[0]
        page.on('pageerror',lambda e:errors.append(str(e)))
        ctx.on('request',lambda r:requests.append((r.method,urlsplit(r.url).path)))
        ctx.on('response',lambda r:errors.append((r.url,r.status)) if r.status>=500 else None)
        def limit(route):
            origin=urlsplit(route.request.url)
            if origin.hostname and origin.hostname!='127.0.0.1':
                outside.append(origin.hostname)
                route.abort()
            else:
                route.continue_()
        ctx.route('**/*',limit)
        return ctx,page

    ctx,p=start()
    try:
        p.goto(base+'/login')
        expect(p.locator('#brief-ready')).to_have_attribute('data-state','ready',timeout=12000)
        assert p.evaluate("async()=> (await (await fetch('/manifest.webmanifest')).json()).start_url")=="/"
        assert not [r for r in requests if r[0]!='GET' or r[1].startswith(('/api/','/agents/','/ws/','/factory'))]
        assert not any(path.startswith('/static/analytics/analytics-frame') for _,path in requests)
        link=p.locator('a[href="/static/brief.html"]')
        expect(link).to_be_visible()
        for width in (1360,390):
            p.set_viewport_size({'width':width,'height':850})
            rect=link.bounding_box()
            assert rect and rect['x']>=0 and rect['x']+rect['width']<=width+1
        assert not errors and not outside
        public_only(p)
        # Repair interrupted browser storage without calling a private API.
        await_id=p.evaluate("""async name=> (await caches.open(name)).delete('/static/js/brief-model.mjs')""",CACHE)
        assert await_id
        p.reload()
        expect(p.locator('#brief-ready')).to_have_attribute('data-state','ready',timeout=12000)
        public_only(p)
        print('PASS login only, consent unchanged, eight public assets and no fleet request',flush=True)
    finally:
        ctx.close()

    requests.clear()
    ctx,p=start(offline=True, small=True)
    try:
        response=p.goto(base+'/')
        assert response.from_service_worker and not p.evaluate('navigator.onLine')
        expect(p.locator('#brief-ready')).to_have_attribute('data-state','ready')
        expect(p.locator('#connect')).to_be_hidden()
        expect(p.locator('#save')).to_be_disabled()
        p.locator('#try').press('Enter')
        expect(p.locator('#count')).to_have_text('3 checks')
        expect(p.locator('#readiness')).to_contain_text('Ready for manual review')
        expect(p.locator('#title')).to_be_focused()
        assert p.locator('#title').evaluate('el=>el.scrollWidth<=el.clientWidth+1')
        p.emulate_media(color_scheme='dark')
        checks(p,args,'brief-example-mobile')
        p.click('#reset')
        expect(p.locator('#title')).to_have_value('')
        p.fill('#title','Compare two delivery windows')
        p.fill('#goal','Flag mismatches before dispatch.')
        p.fill('#scope','Use synthetic rows only. Leave both plans untouched.')
        p.fill('#checks','Report both dates.\nReport both dates.')
        expect(p.locator('#issues')).to_contain_text('repeated')
        partial=download(p)
        p.fill('#checks','Report both dates.\nShow unmatched lines separately.')
        expect(p.locator('#issues li')).to_have_count(0)
        expect(p.locator('#description')).to_contain_text('2. Show unmatched lines separately.')
        saved=download(p)
        assert set(json.loads(saved))=={'format','title','goal','scope','checks'}
        assert p.evaluate("async()=> (await indexedDB.databases()).length")==0
        assert 'Compare two' not in p.evaluate('JSON.stringify([localStorage,sessionStorage])')
        public_only(p)
        assert not [r for r in requests if r[0]!='GET' or r[1].startswith('/api/')]
        print('PASS offline root, editable example, manual task, checks and private file download',flush=True)
    finally:
        ctx.close()

    ctx,p=start(offline=True)
    try:
        response=p.goto(base+'/login?next=/')
        assert response.from_service_worker and not p.evaluate('navigator.onLine')
        expect(p.locator('#title')).to_have_value('')
        file(p,'#file',partial)
        expect(p.locator('#issues')).to_contain_text('repeated')
        file(p,'#file',saved)
        expect(p.locator('#issues li')).to_have_count(0)
        expect(p.locator('#title')).to_have_value('Compare two delivery windows')
        checks(p,args,'brief-recovered-desktop')
        foreign=json.dumps({**json.loads(saved),'autoQueue':True}).encode()
        file(p,'#file',foreign)
        expect(p.locator('#file-status')).to_contain_text('unchanged')
        assert json.loads(download(p))==json.loads(saved)
        assert not operations
        public_only(p)
        # Credentials and program routes get no synthetic online answers offline.
        blocked=p.evaluate("""async()=>{
          const paths=['/api/status','/factory','/agents/brief-test/terminal','/login?next=/factory'];
          return Promise.all(paths.map(async url=>{
            try{await fetch(url);return false;}catch{return true;}
          }));
        }""")
        assert all(blocked)
        print('PASS cold login restart, no automatic disclosure, draft recovery and rejected routing fields',flush=True)
        ctx.set_offline(False)
        expect(p.locator('#connect')).to_be_visible()
        p.click('#connect')
        expect(p.locator('form[action^="/login/dev"] button')).to_be_visible()
        p.click('form[action^="/login/dev"] button')
        expect(p.locator('#openMission')).to_be_enabled(timeout=11000)
        assert p.url==base+'/factory'
        expect(p.locator('#officeChatter')).not_to_be_checked()
        p.click('#openMission')
        p.click('#brief-import summary')
        file(p,'#brief-source',foreign)
        expect(p.locator('#brief-message')).to_contain_text('unchanged')
        expect(p.locator('#brief-review')).to_be_hidden()
        file(p,'#brief-source',partial)
        expect(p.locator('#brief-message')).to_contain_text('repeated')
        p.fill('#missionForm [name=title]','Original draft')
        file(p,'#brief-source',saved)
        expect(p.locator('#brief-payload')).to_contain_text('Show unmatched lines separately')
        p.click('#brief-apply')
        expect(p.locator('#brief-message')).to_contain_text('existing work is unchanged')
        expect(p.locator('#missionForm [name=title]')).to_have_value('Original draft')
        p.fill('#missionForm [name=title]','')
        p.click('#brief-apply')
        expect(p.locator('#missionForm [name=title]')).to_have_value('Compare two delivery windows')
        expect(p.locator('#missionForm [name=needsApproval]')).to_be_checked()
        expect(p.locator('#missionForm [name=assignee]')).to_have_value('')
        assert not p.evaluate("document.querySelector('#missionFormFiles').files.length")
        assert all(call['operation']=='snapshot' for call in operations),operations
        assert p.locator('#brief-bound').is_visible()
        # A selected gateway can disappear on the periodic roster refresh.
        p.evaluate("document.querySelector('#officeHost').value=''")
        p.click('#missionForm button[type=submit]')
        expect(p.locator('#brief-notice')).to_contain_text('Board unavailable or changed')
        assert all(call['operation']=='snapshot' for call in operations)
        p.evaluate("document.querySelector('#officeHost').value='brief-test'")
        print('PASS signed preview, no form replacement, changed board rejected, approval checked, zero writes',flush=True)
        p.click('#missionForm button[type=submit]')
        expect(p.locator('#missionDialog')).not_to_be_visible(timeout=10500)
        expect(p.locator('#officeBoard')).to_contain_text('Compare two delivery windows')
        changes=[c for c in operations if c['operation']!='snapshot']
        assert len(changes)==1 and changes[0]['operation']=='task.create'
        submitted=changes[0]['args']
        assert submitted['needsApproval'] is True and not submitted['assignee'] and not submitted['dependsOn']
        assert '2. Show unmatched lines separately.' in submitted['description']
        public_only(p)
        assert not errors, errors
        assert not outside, outside
    finally:
        ctx.close()

def upgrade(pw,root,base,previous,app):
    old=(previous/'static/sw.js').resolve()
    assert 'v30-scroll-copy' in old.read_text()
    original=app.view_functions['service_worker']
    profile=str(root/'prior')
    try:
        app.view_functions['service_worker']=lambda:app.response_class(
            old.read_bytes(),mimetype='application/javascript',headers={'Cache-Control':'no-store'})
        with pw.chromium.launch_persistent_context(profile,headless=True) as ctx:
            p=ctx.pages[0]
            # Load a prior service worker from the same origin without starting a signed dashboard.
            p.goto(base+'/manifest.webmanifest')
            p.evaluate("""async()=>{await navigator.serviceWorker.register('/sw.js');
                       await navigator.serviceWorker.ready;await caches.open('independent-test')}""")
            assert p.evaluate("async()=> (await caches.keys()).includes('progretech-mesh-shell-v30-scroll-copy')")
    finally:
        app.view_functions['service_worker']=original
    with pw.chromium.launch_persistent_context(profile,headless=True) as ctx:
        p=ctx.pages[0]
        p.goto(base+'/login')
        expect(p.locator('#brief-ready')).to_have_attribute('data-state','waiting',timeout=12000)
        assert p.evaluate("async()=> !!(await navigator.serviceWorker.getRegistration('/')).waiting")
    with pw.chromium.launch_persistent_context(profile,headless=True,offline=True) as ctx:
        p=ctx.pages[0]
        response=p.goto(base+'/')
        assert response.from_service_worker
        expect(p.locator('#brief-ready')).to_have_attribute('data-state','ready')
        expect(p.locator('#title')).to_have_value('')
        public_only(p)
        assert p.evaluate("async()=> (await caches.keys()).includes('independent-test')")
    print('PASS installed v30 waits for open Mesh clients, then offline v31 activates and preserves unrelated caches',flush=True)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--axe',type=Path)
    parser.add_argument('--output',type=Path)
    parser.add_argument('--previous',type=Path)
    args=parser.parse_args()
    if args.output:
        args.output.mkdir(parents=True,exist_ok=True)
    logging.getLogger('werkzeug').setLevel(logging.ERROR)
    with TemporaryDirectory() as temp, sync_playwright() as pw:
        root=Path(temp)
        os.environ.update(XDG_DATA_HOME=temp,HOME=temp,MESH_LOCAL_CONTROL_CENTER='0')
        from local_dev import create_app
        app=create_app(installed_host=False)
        import main as mesh
        from control_center.office import engine
        app.testing=True
        mesh.DEV_AGENT_REGISTRY.clear()
        mesh.DEV_AGENT_REGISTRY['brief-test']={
            'id':'brief-test','owner_id':'local-edwin','name':'Synthetic board',
            'role':'Planner','trust_state':'verified','state':'idle','runtime':'development',
            'office_agent_id':'orchestrator','is_orchestrator':True
        }
        operations=[]
        def relay(host,kind,body,*_):
            assert host=='brief-test'
            if kind=='handoff.list':
                assert not body
                return {'ok':True,'result':{'chatter':{'enabled':False},'handoffs':[]}},200
            assert kind=='factory.office'
            operations.append(body)
            assert body['operation'] in {'snapshot','task.create'}
            result=engine(temp,'brief-test',body['operation'],body['args'])
            result['snapshot']['autoQueueSupported']=True
            return {'ok':True,'result':result},200

        with patch.dict(mesh.GATEWAY_SOCKETS,{'brief-test':object()},clear=True), \
             patch('mesh_office.control_relay.dispatch',side_effect=relay), \
             make_server('127.0.0.1',0,app,threaded=True) as server:
            Thread(target=server.serve_forever,daemon=True).start()
            base='http://127.0.0.1:'+str(server.server_port)
            try:
                workflow(pw,root,base,args,operations)
                state=engine(temp,'brief-test','snapshot')['snapshot']
                assert len(state['tasks'])==1
                task=state['tasks'][0]
                assert task['status']=='blocked' and task['stage']=='blocked'
                assert task['humanQA'][0]['q'] and not task.get('queued') and not task.get('running')
                assert task['title']=='Compare two delivery windows'
                print('PASS one manual authenticated submission, durable blocked task, no queue or agent execution',flush=True)
                if args.previous:
                    upgrade(pw,root,base,args.previous,app)
            finally:
                server.shutdown()


if __name__=='__main__':
    main()
