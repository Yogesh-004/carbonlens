"""Isolated real-browser regression/demo runner. Never touches the user's DB."""
import argparse
import hashlib
import importlib.util
import csv
import json
import os
import socket
import subprocess
import sys
import time
import uuid
import urllib.request
from pathlib import Path
from tools.make_test_documents import make

ROOT = Path(__file__).resolve().parent.parent

def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]

def wait_url(url, process, timeout=60):
    deadline = time.monotonic()+timeout
    while time.monotonic() < deadline:
        if process.poll() is not None: raise RuntimeError(f'Service exited: {url}')
        try:
            with urllib.request.urlopen(url, timeout=2) as response:
                if response.status == 200: return
        except Exception: pass
        time.sleep(.25)
    raise RuntimeError(f'Service did not become healthy: {url}')

def main():
    args = argparse.ArgumentParser()
    args.add_argument('--headed', action='store_true')
    args.add_argument('--demo', action='store_true')
    args.add_argument('--keep-open', action='store_true')
    args.add_argument('--browser-only', action='store_true')
    args.add_argument('--case', default='')
    options = args.parse_args()
    run_id = time.strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:6]
    folder = ROOT/'test-artifacts'/('demo-' if options.demo else 'run-')/run_id
    folder.mkdir(parents=True)
    protected = [ROOT/'data/data/Steel_industry_data.csv', ROOT/'models/energy_forecast.joblib', ROOT/'models/anomaly_detector.joblib']
    before = {str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in protected}
    make(folder/'fixtures')
    env = {**os.environ, 'PYTEST_DISABLE_PLUGIN_AUTOLOAD':'1',
           'CARBONLENS_TEST_REPORT':str(folder/'backend-results.json')}
    backend_results = []
    if not options.browser_only and not options.demo:
        subprocess.run([sys.executable,'-m','pytest','tests','-q','-p','no:cacheprovider',
            '--basetemp='+str(folder/'pytest-temp')],cwd=ROOT,env=env)
        if (folder/'backend-results.json').exists(): backend_results=json.loads((folder/'backend-results.json').read_text())
    api_port, web_port = free_port(), free_port()
    database = folder/'test.sqlite'
    env.update(DATABASE_URL='sqlite:///'+database.as_posix(), UPLOAD_DIR=str(folder/'uploads'),
        DOCUMENT_PROVIDER='tinyllama', DOCUMENT_ALLOW_EXTERNAL='false', GEMINI_API_KEY='',
        CORS_ORIGINS=f'http://127.0.0.1:{web_port}', VITE_API_URL=f'http://127.0.0.1:{api_port}',
        VITE_CACHE_DIR=str(folder/'vite-cache'))
    config = {'baseURL':f'http://127.0.0.1:{web_port}', 'apiURL':f'http://127.0.0.1:{api_port}',
        'folder':str(folder), 'headed':options.headed, 'demo':options.demo, 'keepOpen':options.keep_open,
        'case':options.case, 'name':('DEMO' if options.demo else 'TEST')+' CarbonLens '+run_id}
    (folder/'run-config.json').write_text(json.dumps(config,indent=2))
    factors = list(csv.DictReader((ROOT/'data/data/reference/emission_factors.csv').open(encoding='utf-8-sig')))
    references = {'factors':factors}
    for name in ['model_metadata','evaluation_metrics','forecast_series','anomaly_series']:
        references[name]=json.loads((ROOT/'models'/f'{name}.json').read_text())
    references['actions']=json.loads((ROOT/'data/data/reference/action_library.json').read_text())
    references['finance']=json.loads((ROOT/'data/data/reference/finance_schemes.json').read_text())
    (folder/'references.json').write_text(json.dumps(references))
    services = []
    try:
        for name, command, cwd in [
            ('backend',[sys.executable,'-m','uvicorn','backend.main:app','--host','127.0.0.1','--port',str(api_port)],ROOT),
            ('frontend',['node.exe','node_modules/vite/bin/vite.js','--host','127.0.0.1','--port',str(web_port),'--strictPort'],ROOT/'frontend')]:
            with (folder/f'{name}.log').open('w') as log:
                services.append(subprocess.Popen(command,cwd=cwd,env=env,stdout=log,stderr=log,
                    creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)))
        wait_url(config['apiURL']+'/api/health',services[0])
        wait_url(config['baseURL'],services[1])
        print('Isolated application: '+config['baseURL'],flush=True)
        command=['node','tests/browser/workflows.cjs',str(folder/'run-config.json')]
        if options.keep_open:
            completed=subprocess.Popen(command,cwd=ROOT,env=env)
            while completed.poll() is None and not (folder/'browser-complete.json').exists(): time.sleep(.25)
        else:
            completed=subprocess.run(command,cwd=ROOT,env=env)
        browser_results=json.loads((folder/'browser-results.json').read_text()) if (folder/'browser-results.json').exists() else [
            {'name':'browser startup','status':'BLOCKED','expected':'Launch Chromium and execute real UI workflows',
             'actual':f'Browser runner exited {completed.returncode}; see process output.'}]
        if not any(r['name']=='Z_browser_health' for r in browser_results):
            browser_results.append({'name':'Incomplete browser suite','status':'FAIL',
                'expected':'Execute every workflow through final dashboard',
                'actual':f'Browser process exited {completed.returncode} before the final workflow. Remaining cases were not executed.'})
        restart_results=[]
        if not options.keep_open:
            started=time.monotonic()
            record={'name':'Application restart persistence','expected':'Isolated SQLite business records and workflow progress survive a real backend restart','status':'PASS'}
            try:
                def read_json(path):
                    with urllib.request.urlopen(config['apiURL']+path,timeout=5) as response: return json.load(response)
                businesses=read_json('/api/businesses')
                workflows={str(row['id']):read_json(f"/api/businesses/{row['id']}/workflow") for row in businesses}
                services[0].terminate();services[0].wait(timeout=8)
                with (folder/'backend-restart.log').open('w') as log:
                    restarted=subprocess.Popen([sys.executable,'-m','uvicorn','backend.main:app','--host','127.0.0.1','--port',str(api_port)],cwd=ROOT,env=env,stdout=log,stderr=log,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                services.append(restarted)
                wait_url(config['apiURL']+'/api/health',restarted,timeout=30)
                assert read_json('/api/businesses')==businesses
                assert {str(row['id']):read_json(f"/api/businesses/{row['id']}/workflow") for row in businesses}==workflows
                record['actual']='Business identifiers, profile data and record-derived workflow progress matched after restart.'
            except Exception as exc:
                record.update(status='FAIL',actual=str(exc))
            record['duration_seconds']=time.monotonic()-started
            restart_results.append(record)
        results=backend_results+browser_results+restart_results
        summary={status:sum(r['status']==status for r in results) for status in ['PASS','FAIL','BLOCKED']}
        preservation = all(hashlib.sha256(p.read_bytes()).hexdigest()==before[str(p)] for p in protected)
        if not preservation:
            results.append({'name':'Real dataset/model preservation','status':'FAIL','expected':'Protected hashes unchanged','actual':'A protected file changed.'})
            summary['FAIL']+=1
        dependencies = [
            {'name':'PyMuPDF PDF extraction/inspection','status':'PASS' if importlib.util.find_spec('pymupdf') else 'BLOCKED',
             'actual':'Preferred engine used when installed; this run supports explicit pypdf + PDFium fallback.'},
            {'name':'PaddleOCR CPU provider','status':'PASS' if importlib.util.find_spec('paddleocr') else 'BLOCKED',
             'actual':'Optional adapter requires local pretrained weights. Windows English OCR fallback exercised in integration tests.'},
        ]
        report={'run_id':run_id,'summary':summary,'database':str(database),'test_data_only':True,
                'protected_hashes_unchanged':preservation,'dependency_checks':dependencies,'results':results}
        (folder/'report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
        lines=['# CarbonLens automated execution', '',f'Run: {run_id}',f'Counts: {summary}',
            '', '| Test | Status | Seconds | Actual outcome | Screenshot |', '|---|---|---:|---|---|']
        for r in results:
            actual=r.get('actual','').replace('|','/').replace('\n',' ')[:600]
            lines.append(f"| {r['name']} | {r['status']} | {r.get('duration_seconds',0):.2f} | {actual} | {r.get('screenshot','')} |")
        lines += ['', '## Dependency checks (separate from functional counts)', '']
        lines += [f"- {d['name']}: {d['status']}. {d['actual']}" for d in dependencies]
        lines += ['', f'Real UCI dataset and saved ML artifacts unchanged: {preservation}.',
                  'Browser console/network diagnostics: browser-errors.json. Trace: browser-trace.zip.']
        (folder/'report.md').write_text('\n'.join(lines),encoding='utf-8')
        (ROOT/'test-artifacts/latest.json').write_text(json.dumps({'folder':str(folder),'summary':summary},indent=2))
        print(json.dumps({'report':str(folder/'report.md'),'summary':summary}),flush=True)
        if options.keep_open and completed.poll() is None:
            print('Demo report is saved. Close the Chromium demo window to stop its isolated services.',flush=True)
            completed.wait()
        return 1 if summary['FAIL'] or summary['BLOCKED'] else 0
    finally:
        for service in services:
            service.terminate()
        for service in services:
            try: service.wait(timeout=8)
            except subprocess.TimeoutExpired: service.kill()

if __name__ == '__main__': raise SystemExit(main())
