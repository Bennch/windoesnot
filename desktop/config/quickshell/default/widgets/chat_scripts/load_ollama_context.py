"""Part of the AI chat panel (CopilotPanel.qml); started by its Process loadOllamaContextProc. Moved here out of the QML string."""
import json, subprocess, sys
url = sys.argv[1].rstrip('/') + '/api/show'
model = sys.argv[2]
payload = json.dumps({'model': model})
ctx = 0
try:
    raw = subprocess.check_output(['curl', '-sf', '--max-time', '4', '-X', 'POST', url, '-H', 'Content-Type: application/json', '-d', payload], stderr=subprocess.DEVNULL)
    data = json.loads(raw.decode('utf-8', 'replace'))
    info = data.get('model_info', {}) or {}
    for key, value in info.items():
        lk = str(key).lower()
        if 'context_length' in lk or 'n_ctx_train' in lk or lk.endswith('.context_length'):
            try:
                ctx = int(value)
                if ctx > 0: break
            except:
                pass
    if not ctx:
        opts = data.get('parameters', '') or ''
        for part in str(opts).split('\n'):
            if 'num_ctx' in part:
                digits = ''.join(ch for ch in part if ch.isdigit())
                if digits:
                    ctx = int(digits)
                    break
except:
    pass
print(json.dumps({'context': ctx}))
