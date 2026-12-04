"""Part of the AI chat panel (CopilotPanel.qml); started by its Process testKeyProc. Moved here out of the QML string."""
import sys, os, subprocess, json
from curl_cfg import curl_cfg
url    = sys.argv[1]
header = os.environ.get('WDN_TEST_HEADER', '')
extra  = os.environ.get('WDN_TEST_EXTRA', '')
body   = sys.argv[2]
cfg    = curl_cfg([h for h in (header, extra) if h])
def err_msg(raw):
    try: return json.loads(raw).get('error',{}).get('message', raw)
    except: return (raw or 'HTTP-Fehler')[:120]
if body:
    cmd = ['curl', '-s', '--max-time', '8', '-w', '\n%{http_code}', '-X', 'POST', url, '-K', cfg]
    cmd += ['-H', 'Content-Type: application/json', '-d', body]
    r = subprocess.run(cmd, capture_output=True, text=True)
    parts = r.stdout.strip().rsplit('\n', 1)
    status = int(parts[-1]) if len(parts) > 1 and parts[-1].isdigit() else 0
    if status in (401, 403):
        print('error:' + err_msg(parts[0] if parts else ''))
    else:
        print('ok')
else:
    cmd = ['curl', '-sf', '--max-time', '8', url, '-K', cfg]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode == 0:
        print('ok')
    else:
        print('error:' + err_msg(r.stderr.strip() or r.stdout.strip()))
try: os.unlink(cfg)
except: pass
sys.stdout.flush()
