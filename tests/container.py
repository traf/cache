#!/usr/bin/env python3
"""Run a built image with no network and disposable Docker volumes only."""
import argparse
import json
from pathlib import Path
import secrets
import subprocess
import tempfile
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]


def run(image, platform):
    name = 'cache-fixture-' + uuid.uuid4().hex[:10]
    volumes = [name + '-data', name + '-source']
    def docker(*args, check=True):
        return subprocess.run(['docker', *args], text=True, capture_output=True, check=check)
    with tempfile.TemporaryDirectory(prefix='cache-container-', dir=ROOT / '.build') as temporary:
        env = Path(temporary) / 'environment'
        # The in-container fixture emulates Umbrel's trusted gateway over loopback.
        env.write_text('CACHE_TRUSTED_PROXY=127.0.0.1\n')
        env.chmod(0o600)
        mounts = ['--mount', f'type=volume,src={volumes[0]},dst=/data',
                  '--mount', f'type=volume,src={volumes[1]},dst=/umbrel-home']
        try:
            for volume in volumes: docker('volume', 'create', volume)
            # Ownership adjustment applies only to fresh, task-owned volumes.
            docker('run', '--rm', '--network', 'none', '--platform', platform, '--user', '0:0', *mounts, image,
                   'python', '-c', 'import os; [os.chown(p,1000,1000) for p in ["/data","/umbrel-home"]]')
            docker('run', '-d', '--name', name, '--platform', platform, '--network', 'none', '--init',
                   '--read-only', '--tmpfs', '/tmp:mode=1777,size=16m', '--cap-drop', 'ALL',
                   '--security-opt', 'no-new-privileges:true', '--env-file', str(env), *mounts, image)
            client = '''import base64,json,os,urllib.request,urllib.error
http=urllib.request.build_opener(urllib.request.ProxyHandler({}))
base='http://127.0.0.1:8090'
headers={'Host':'umbrel.local:3453','X-Forwarded-Host':'umbrel.local:3453','X-Forwarded-Proto':'https'}
def request(path,body=None,csrf=None):
 h=dict(headers)
 if body is not None: h.update({'Content-Type':'application/json','Origin':'https://umbrel.local:3453'})
 if csrf: h['X-Cache-CSRF']=csrf
 data=json.dumps(body).encode() if body is not None else None
 with http.open(urllib.request.Request(base+path,data=data,headers=h),timeout=40) as response: return json.load(response)
'''
            def inside(code):
                result = docker('exec', name, 'python', '-c', client + '\n' + code, check=False)
                if result.returncode:
                    raise RuntimeError(result.stderr[-2000:])
                return result.stdout.strip()
            def wait_ready():
                last = None
                for _ in range(80):
                    try:
                        return inside("print(request('/api/status')['engine'])")
                    except RuntimeError as error:
                        last = error
                        time.sleep(0.25)
                raise last
            assert wait_ready() == 'notStarted'
            inside('''assert os.getuid()==1000
assert request('/api/status')['pairedDevice'] is None
try:
 http.open(base+'/api/status')
 raise AssertionError('setup accepted without the Umbrel gateway headers')
except urllib.error.HTTPError as error:
 assert error.code==400 and not error.headers.get('WWW-Authenticate')
plain=dict(headers,**{'X-Forwarded-Proto':'http'})
assert json.loads(http.open(urllib.request.Request(base+'/api/status',headers=plain)).read())['pairedDevice'] is None
state=request('/api/status')
import subprocess,xml.etree.ElementTree as ET,tempfile
with tempfile.TemporaryDirectory() as peer:
 subprocess.run(['syncthing','generate','--home='+peer,'--no-port-probing'],check=True,stdout=subprocess.DEVNULL)
 peer_id=ET.parse(peer+'/config.xml').getroot().find('device').get('id')
offer=request('/api/connect',{'consent':'yes','deviceID':peer_id,'name':'Fixture Mac'},state['csrf'])['offer']
assert offer['macDeviceID']==peer_id and offer['folders']==[]
from pathlib import Path
Path('/umbrel-home/Fixture').mkdir()
offer=request('/api/connect',{'consent':'yes','deviceID':peer_id,'name':'Fixture Mac'},state['csrf'])['offer']
assert len(offer['folders'])==1
state=request('/api/status')
assert state['engine']=='running' and state['deviceID']
from pathlib import Path
Path('/umbrel-home/Fixture/keep.txt').write_text('source survives')
# Linux socket table: admin port 8386 must bind only to 127.0.0.1.
listeners=[line.split()[1] for line in Path('/proc/net/tcp').read_text().splitlines()[1:] if line.split()[3]=='0A']
assert '0100007F:20C2' in listeners and '00000000:20C2' not in listeners
''')
            print('PASS', platform, 'non-root read-only container, HTTP and HTTPS through the gateway only, explicit setup and loopback admin', flush=True)
            # Model another app creating a root-owned Home directory. It must
            # never enter the saved catalog or stop already configured folders.
            docker('run', '--rm', '--network', 'none', '--platform', platform, '--user', '0:0',
                   '--mount', f'type=volume,src={volumes[1]},dst=/umbrel-home', image,
                   'python', '-c', 'from pathlib import Path; Path("/umbrel-home/App-created").mkdir(mode=0o755)')
            for _ in range(100):
                if inside("print('App-created' in (request('/api/status')['problem'] or ''))") == 'True':
                    break
                time.sleep(0.25)
            else:
                raise AssertionError('The inaccessible new folder was not reported')
            inside('''from pathlib import Path
state=request('/api/status')
assert state['engine']=='running' and 'read and write access' in state['problem']
record=json.loads(Path('/data/session.json').read_text())
assert [folder['name'] for folder in record['folders']]==['Fixture']
assert not Path('/umbrel-home/App-created/.stfolder').exists()
assert Path('/umbrel-home/App-created').stat().st_uid==0
assert Path('/umbrel-home/Fixture/keep.txt').read_text()=='source survives'
''')
            print('PASS', platform, 'root-owned new folder leaves existing engine and saved catalog intact', flush=True)
            first = inside("print(request('/api/status')['deviceID'])")
            inside('''from pathlib import Path
state=request('/api/status')
peer=state['pairedDevice']['deviceID']
assert request('/api/revoke',{'deviceID':peer,'consent':'revoke'},state['csrf'])=={'revoked':True}
assert request('/api/status')['pairedDevice'] is None
assert Path('/umbrel-home/Fixture/keep.txt').read_text()=='source survives'
''')
            docker('restart', '--time', '30', name)
            assert wait_ready() == 'running'
            assert inside("print(request('/api/status')['deviceID'])") == first
            assert inside("print(request('/api/status')['pairedDevice'] is None)") == 'True'
            print('PASS', platform, 'authenticated revocation survives restart without resetting identity or files', flush=True)
            docker('stop', '--time', '30', name)
            docker('rm', name)
            docker('volume', 'rm', volumes[0])
            result = docker('run', '--rm', '--network', 'none', '--platform', platform,
                            '--mount', f'type=volume,src={volumes[1]},dst=/umbrel-home,readonly', image,
                            'python', '-c', 'from pathlib import Path; assert Path("/umbrel-home/Fixture/keep.txt").read_text()=="source survives"')
            print('PASS', platform, 'identity survives restart; source survives app/container data removal', flush=True)
        finally:
            docker('rm', '-f', name, check=False)
            for volume in volumes: docker('volume', 'rm', volume, check=False)
    print('CLEANED fixture containers, volumes and credentials', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--platform', choices=['linux/amd64', 'linux/arm64'], required=True)
    parser.add_argument('--image', required=True)
    args = parser.parse_args()
    run(args.image, args.platform)
