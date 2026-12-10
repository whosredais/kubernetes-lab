"""Exécute les manipulations sur un cluster explicitement choisi et conserve les preuves."""
from pathlib import Path
import argparse
from datetime import datetime, timezone
import json
import socket
import subprocess
import time
import urllib.request

parser = argparse.ArgumentParser()
parser.add_argument('--kubectl', default='kubectl')
parser.add_argument('--kubeconfig', required=True)
parser.add_argument('--context', required=True)
parser.add_argument('--proofs', required=True)
args = parser.parse_args()
ROOT = Path(__file__).resolve().parent
PROOFS = Path(args.proofs).resolve()
PROOFS.mkdir(parents=True, exist_ok=True)
NAMESPACE = 'lab-kubernetes'
BASE = [args.kubectl, '--kubeconfig', args.kubeconfig, '--context', args.context, '-n', NAMESPACE]
TRANSCRIPT = PROOFS / 'commandes-et-resultats.log'
TRANSCRIPT.write_text('', encoding='utf-8')

def log(text):
    print(text, flush=True)
    with TRANSCRIPT.open('a', encoding='utf-8') as f:
        f.write(text + '\n')

def k(*command, check=True, timeout=210, record=True):
    if record:
        log('\n$ kubectl --context ' + args.context + ' -n ' + NAMESPACE + ' ' + ' '.join(command))
    p = subprocess.run(BASE + list(command), capture_output=True, text=True,
                       encoding='utf-8', errors='replace', timeout=timeout)
    if record:
        log(p.stdout.rstrip())
        if p.stderr:
            log(p.stderr.rstrip())
    if check and p.returncode:
        raise RuntimeError('kubectl a échoué : ' + ' '.join(command) + '\n' + p.stderr)
    return p.stdout

def obj(*command):
    return json.loads(k(*command, '-o', 'json', record=False))

def save(name, value):
    (PROOFS / name).write_text(json.dumps(value, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')

def snapshot(name):
    pods = obj('get', 'pods', '-l', 'app=nginx')
    save(name + '-pods.json', pods)
    k('get', 'pods', '-l', 'app=nginx', '-o', 'wide')
    return pods['items']

def ready_pods(count, timeout=180):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        items = obj('get', 'pods', '-l', 'app=nginx')['items']
        active = [p for p in items if not p['metadata'].get('deletionTimestamp')]
        ready = [p for p in active if any(c['type'] == 'Ready' and c['status'] == 'True'
                                        for c in p['status'].get('conditions', []))]
        if len(active) == count and len(ready) == count:
            return ready
        time.sleep(2)
    raise RuntimeError('Nombre de Pods Ready attendu non atteint : ' + str(count))

def scale(count, name):
    k('scale', 'deployment', 'deployment-nginx', '--replicas=' + str(count))
    k('rollout', 'status', 'deployment/deployment-nginx', '--timeout=180s')
    pods = ready_pods(count)
    snapshot(name)
    deployment = obj('get', 'deployment', 'deployment-nginx')
    save(name + '-deployment.json', deployment)
    assert deployment['spec']['replicas'] == count
    return pods

def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]

class Forward:
    def __init__(self, resource, name):
        self.resource, self.name = resource, name
    def __enter__(self):
        self.port = free_port()
        self.output = (PROOFS / (self.name + '-port-forward.log')).open('w', encoding='utf-8')
        self.process = subprocess.Popen(BASE + ['port-forward', self.resource, str(self.port) + ':80',
                                                '--address=127.0.0.1'],
                                        stdout=self.output, stderr=subprocess.STDOUT)
        self.url = 'http://127.0.0.1:' + str(self.port) + '/'
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            try:
                self.response = self.request()
                return self
            except OSError:
                if self.process.poll() is not None:
                    break
                time.sleep(0.5)
        self.__exit__(None, None, None)
        raise RuntimeError('Port-forward indisponible : ' + self.resource)
    def request(self):
        with urllib.request.urlopen(self.url, timeout=3) as response:
            body = response.read().decode('utf-8')
            assert response.status == 200 and 'Welcome to nginx!' in body
            return {'status': response.status, 'server': response.headers.get('Server'), 'nginxWelcome': True}
    def __exit__(self, *exc):
        self.process.terminate()
        try:
            self.process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
        self.output.close()

log('Lab Kubernetes — ' + datetime.now(timezone.utc).isoformat())
version = obj('version')
save('00-versions.json', version)
k('cluster-info')
nodes = obj('get', 'nodes')
save('01-nodes.json', nodes)
assert nodes['items'] and all(any(c['type'] == 'Ready' and c['status'] == 'True'
                                for c in n['status']['conditions']) for n in nodes['items'])
k('get', 'nodes', '-o', 'wide')
for node in nodes['items']:
    details = k('describe', 'node', node['metadata']['name'])
    (PROOFS / '02-describe-node.txt').write_text(details, encoding='utf-8')

# L'espace du lab doit être neuf ; le script ne modifie pas un namespace déjà utilisé.
existing = k('get', 'namespace', NAMESPACE, '--ignore-not-found', record=False)
if existing.strip():
    raise RuntimeError('Namespace déjà présent : le conserver ou nettoyer explicitement ce lab avant de rejouer.')
k('apply', '-f', str(ROOT / 'namespace.yaml'))
k('apply', '-f', str(ROOT / 'pod-nginx.yaml'))
k('wait', '--for=condition=Ready', 'pod/mon-premier-pod', '--timeout=180s')
pod = obj('get', 'pod', 'mon-premier-pod')
save('03-pod-initial.json', pod)
snapshot('03-pod-initial')
k('describe', 'pod', 'mon-premier-pod')
with Forward('pod/mon-premier-pod', '04-pod') as forward:
    save('04-pod-http.json', forward.response)
k('logs', 'mon-premier-pod')
k('delete', 'pod', 'mon-premier-pod', '--wait=true')
assert not obj('get', 'pods')['items']
snapshot('05-pod-supprime')

k('apply', '-f', str(ROOT / 'deployment-nginx.yaml'))
k('rollout', 'status', 'deployment/deployment-nginx', '--timeout=180s')
assert len(ready_pods(3)) == 3
snapshot('06-deployment-3')
save('06-deployment-3.json', obj('get', 'deployment', 'deployment-nginx'))
scale(5, '07-scale-5')
before = scale(1, '08-scale-1')[0]

start = time.monotonic()
k('delete', 'pod', before['metadata']['name'], '--wait=false')
k('wait', '--for=delete', 'pod/' + before['metadata']['name'], '--timeout=120s')
after = ready_pods(1)[0]
assert after['metadata']['uid'] != before['metadata']['uid']
assert after['metadata']['name'] != before['metadata']['name']
recovery = {'before': {'name': before['metadata']['name'], 'uid': before['metadata']['uid']},
            'after': {'name': after['metadata']['name'], 'uid': after['metadata']['uid']},
            'recoverySeconds': round(time.monotonic() - start, 2), 'readyReplicas': 1}
save('09-auto-reparation.json', recovery)
snapshot('09-auto-reparation')
k('describe', 'deployment', 'deployment-nginx')
k('get', 'events', '--sort-by=.metadata.creationTimestamp')

# Compléments aux dix étapes fournies : Service et rolling update des objectifs.
scale(3, '10-service-replicas-3')
k('apply', '-f', str(ROOT / 'service-nginx.yaml'))
service = obj('get', 'service', 'service-nginx')
save('10-service.json', service)
assert service['spec']['type'] == 'ClusterIP'
with Forward('service/service-nginx', '10-service') as forward:
    save('10-service-http.json', forward.response)
save('10-endpointslices.json', obj('get', 'endpointslices', '-l', 'kubernetes.io/service-name=service-nginx'))

# Les requêtes partent depuis un Pod vers le DNS du Service : pas de port-forward
# pendant le rolling update, car il s'attache à un seul Pod et pourrait couper.
probe_code = 'errors=0; i=0; while [ "$i" -lt 1200 ]; do if wget -q -T 2 -O /dev/null http://service-nginx.lab-kubernetes.svc.cluster.local; then echo HTTP_OK; else echo HTTP_ERROR; errors=$((errors+1)); fi; i=$((i+1)); if [ -f /tmp/stop ] && [ "$i" -ge 100 ]; then break; fi; sleep 0.25; done; echo ERRORS=$errors; test "$errors" -eq 0'
probe_image = 'nginx:stable-alpine@sha256:f0727776f9401cbf050049551a438f4a5343b007220b14c9432af54a0bb9a849'
k('run', 'probe-service', '--image=' + probe_image, '--restart=Never', '--labels=role=probe',
  '--command', '--', 'sh', '-c', probe_code)
k('wait', '--for=jsonpath={.status.phase}=Running', 'pod/probe-service', '--timeout=120s')
old_pods = obj('get', 'pods', '-l', 'app=nginx')['items']
new_image = 'nginx:mainline-alpine@sha256:15306c4d74667b1bc983f3683fd35331b2eceb1325c860df6905b568b3a0ebbb'
k('set', 'image', 'deployment/deployment-nginx', 'conteneur-nginx=' + new_image)
k('rollout', 'status', 'deployment/deployment-nginx', '--timeout=180s')
rolled = ready_pods(3)
assert all(p['spec']['containers'][0]['image'] == new_image for p in rolled)
k('exec', 'probe-service', '--', 'touch', '/tmp/stop')
deadline = time.monotonic() + 90
while time.monotonic() < deadline:
    probe = obj('get', 'pod', 'probe-service')
    if probe['status']['phase'] in {'Succeeded', 'Failed'}:
        break
    time.sleep(1)
probe_logs = k('logs', 'probe-service')
(PROOFS / '11-rolling-http.log').write_text(probe_logs, encoding='utf-8')
assert probe['status']['phase'] == 'Succeeded' and 'ERRORS=0' in probe_logs
request_count = probe_logs.count('HTTP_OK')
assert request_count >= 100
k('delete', 'pod', 'probe-service', '--wait=true')
save('11-rolling-update.json', {'fromImage': probe_image, 'toImage': new_image,
    'oldUids': [p['metadata']['uid'] for p in old_pods],
    'newUids': [p['metadata']['uid'] for p in rolled], 'successfulRequests': request_count, 'failedRequests': 0})
snapshot('11-rolling-update')
k('rollout', 'history', 'deployment/deployment-nginx')

# Retour à la version déclarée et à un seul réplica pour économiser les ressources.
k('rollout', 'undo', 'deployment/deployment-nginx')
k('rollout', 'status', 'deployment/deployment-nginx', '--timeout=180s')
final = scale(1, '12-final')
assert final[0]['spec']['containers'][0]['image'] == probe_image
with Forward('service/service-nginx', '12-final') as forward:
    final_http = forward.response
save('12-final-service-http.json', final_http)
k('get', 'deployments,replicasets,pods,services', '-o', 'wide')
save('12-final-events.json', obj('get', 'events'))

result = {'date': datetime.now(timezone.utc).isoformat(), 'context': args.context,
    'namespace': NAMESPACE, 'kubernetesVersion': version['serverVersion']['gitVersion'],
    'nodes': len(nodes['items']), 'standalonePodCreatedAndDeleted': True,
    'scaling': [3,5,1], 'selfHealing': recovery,
    'service': {'type': 'ClusterIP', 'httpStatus': final_http['status'], 'nginxWelcome': True},
    'rollingUpdate': {'successfulRequests': request_count, 'failedRequests': 0, 'rollbackVerified': True},
    'finalReplicas': 1, 'initialAndFinalImage': probe_image, 'updateImage': new_image,
    'limitations': ['Un seul noeud ; aucune panne de noeud ni haute disponibilité multi-noeuds démontrée.',
                    'Avec un seul réplica, supprimer un Pod peut interrompre le service le temps de sa recréation.',
                    'Des requêtes réussies pendant une mise à jour ne constituent pas une garantie absolue de disponibilité.']}
save('LAB-RESULTATS.json', result)
(ROOT / 'LAB-RESULTATS.json').write_text(json.dumps(result, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
log('\nLAB TERMINE : ' + json.dumps(result, ensure_ascii=False))
