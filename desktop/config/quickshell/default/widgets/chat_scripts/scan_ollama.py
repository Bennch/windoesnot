"""Part of the AI chat panel (CopilotPanel.qml); started by its Process scanOllamaProc. Moved here out of the QML string."""
import socket, subprocess, json, concurrent.futures, sys
# Scan for Ollama servers only
def scan_ollama(ip, port=11434):
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(0.3)
        result = sock.connect_ex((ip, port))
        sock.close()
        if result == 0:
            try:
                r = subprocess.check_output(['curl', '-sf', '--max-time', '1', f'http://{ip}:{port}/api/tags'], stderr=subprocess.DEVNULL)
                data = json.loads(r)
                model_count = len(data.get('models', []))
                version = data.get('version', '')
                return {'url': f'http://{ip}:{port}', 'ip': ip, 'port': port, 'version': f'{model_count} models' + (f' • {version}' if version else '')}
            except: pass
        return None
    except: return None

# Get local subnet
def get_local_subnet():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(('8.8.8.8', 80))
        local_ip = s.getsockname()[0]
        s.close()
        return '.'.join(local_ip.split('.')[:3])
    except:
        try:
            result = subprocess.check_output(['ip', 'addr', 'show'], text=True)
            for line in result.split('\n'):
                if 'inet ' in line and '127.0.0.1' not in line:
                    ip = line.split()[1].split('/')[0]
                    return '.'.join(ip.split('.')[:3])
        except: pass
        return '192.168.1'

base = get_local_subnet()
print(f'Scanning {base}.0/24 for Ollama servers...', file=sys.stderr)

# Get all local IPs
local_ips = ['127.0.0.1']
try:
    result = subprocess.check_output(['ip', 'addr', 'show'], text=True)
    for line in result.split('\n'):
        if 'inet ' in line and '127.0.0.1' not in line:
            ip = line.split()[1].split('/')[0]
            local_ips.append(ip)
except: pass

found = []
# Priority IPs first
priority = [1, 2] + list(range(100, 111)) + list(range(200, 221)) + list(range(170, 191))
other = [i for i in range(1, 255) if i not in priority]
all_ips = priority + other

with concurrent.futures.ThreadPoolExecutor(max_workers=50) as executor:
    futures = {executor.submit(scan_ollama, f'{base}.{i}'): i for i in all_ips}
    for future in concurrent.futures.as_completed(futures):
        result = future.result()
        if result:
            found.append(result)
            print(f"Found Ollama: {result['url']} - {result.get('version', '')}", file=sys.stderr)
            if len(found) >= 10: break

print(json.dumps({'found': found, 'localIps': local_ips}))
