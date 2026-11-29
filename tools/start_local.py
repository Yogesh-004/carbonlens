"""Start local servers without changing PowerShell execution policy."""
import socket
import os
import subprocess
import sys
import json
import time
import urllib.request
from pathlib import Path

root = Path(__file__).resolve().parent.parent
logs = root / 'logs'
logs.mkdir(exist_ok=True)

def running(port):
    with socket.socket() as sock:
        sock.settimeout(1)
        return sock.connect_ex(('127.0.0.1', port)) == 0

backend_port = int(os.getenv('CARBONLENS_BACKEND_PORT', '8000'))
frontend_port = int(os.getenv('CARBONLENS_FRONTEND_PORT', '5173'))
if running(backend_port):
    try:
        with urllib.request.urlopen(f'http://127.0.0.1:{backend_port}/openapi.json', timeout=3) as response:
            paths = json.load(response)['paths']
        if '/api/local-model-status' not in paths:
            backend_port, frontend_port = 8001, 5174
            while running(backend_port) or running(frontend_port):
                try:
                    with urllib.request.urlopen(f'http://127.0.0.1:{backend_port}/openapi.json',timeout=2) as response:
                        if '/api/local-model-status' in json.load(response)['paths']: break
                except Exception: pass
                backend_port += 1; frontend_port += 1
            print(f'Preserving older servers. Updated application uses ports {backend_port} / {frontend_port}.')
    except Exception:
        raise SystemExit('Configured backend port is occupied by an unrecognized service. Set CARBONLENS_BACKEND_PORT and CARBONLENS_FRONTEND_PORT.')
backend = [sys.executable]
if os.getenv('CARBONLENS_USE_LEGACY_RUNTIME') == '1' and (root / '.runtime-paths.json').exists():
    backend += [str(root / 'tools/local_runtime.py'), 'uvicorn']
else:
    backend += ['-m', 'uvicorn']
backend += ['backend.main:app', '--host', '127.0.0.1', '--port', str(backend_port)]
frontend = ['node.exe', 'node_modules/vite/bin/vite.js', '--host', '127.0.0.1', '--port', str(frontend_port), '--strictPort']
for name, port, command, directory in [('backend', backend_port, backend, root), ('frontend', frontend_port, frontend, root / 'frontend')]:
    if not running(port):
        with (logs / f'{name}.log').open('a') as log:
            environment = {**os.environ, 'VITE_API_URL': f'http://127.0.0.1:{backend_port}',
                'CORS_ORIGINS': f'http://127.0.0.1:{frontend_port},http://localhost:{frontend_port}'}
            process = subprocess.Popen(command, cwd=directory, stdout=log, stderr=log, env=environment,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            print(f'Started {name}, PID {process.pid}')
for port, path in [(backend_port, '/api/health'), (frontend_port, '/')]:
    deadline = time.monotonic() + 25
    while True:
        try:
            with urllib.request.urlopen(f'http://127.0.0.1:{port}{path}', timeout=2) as response:
                if response.status == 200: break
        except Exception:
            if time.monotonic() > deadline:
                raise SystemExit(f'Service on port {port} did not become healthy. Check logs.')
            time.sleep(.25)
print(f'Frontend: http://127.0.0.1:{frontend_port} | API: http://127.0.0.1:{backend_port}/docs')

try:
    with urllib.request.urlopen(f'http://127.0.0.1:{backend_port}/api/local-model-status',timeout=5) as response:
        local=json.load(response);print('TinyLlama:',local.get('model') or local['message'])
    with urllib.request.urlopen(f'http://127.0.0.1:{backend_port}/api/health',timeout=5) as response:
        state=json.load(response);print('SQLite:',state['database'],'| Industrial artifacts:',state['models_available'])
except Exception: print('Local model status check unavailable; application remains accessible.')
