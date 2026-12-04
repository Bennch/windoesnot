"""Part of the AI chat panel (CopilotPanel.qml); started by its Process scanOpenclawProc. Moved here out of the QML string."""
import socket, subprocess, json, concurrent.futures, sys
# Scan for OpenClaw Gateways (port 18789)
def scan_openclaw(ip, port=18789):
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(0.3)
        result = sock.connect_ex((ip, port))
        sock.close()
        if result == 0:
            # Port is open - assume it's OpenClaw Gateway
            return {
                'url': f'ws://{ip}:{port}',
                'ip': ip,
                'port': port,
                'hostname': ip,
                'displayName': f'OpenClaw Gateway ({ip})',
                'version': 'Gateway'
            }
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
print(f'Scanning {base}.0/24 for OpenClaw Gateways (port 18789)...', file=sys.stderr)

found = []
# Priority IPs
priority = [1, 2] + list(range(100, 111)) + list(range(200, 221)) + list(range(170, 191))
other = [i for i in range(1, 255) if i not in priority]
all_ips = priority + other

found_ips = set()
with concurrent.futures.ThreadPoolExecutor(max_workers=50) as executor:
    futures = {executor.submit(scan_openclaw, f'{base}.{i}'): i for i in all_ips}
    for future in concurrent.futures.as_completed(futures):
        result = future.result()
        if result:
            # Prevent duplicates
            ip_key = result['ip'] + ':' + str(result['port'])
            if ip_key not in found_ips:
                found_ips.add(ip_key)
                found.append(result)
                print(f"Found OpenClaw Gateway: {result['ip']}:{result['port']}", file=sys.stderr)
            if len(found) >= 10: break

print(json.dumps({'found': found}))
