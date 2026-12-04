"""Part of the AI chat panel (CopilotPanel.qml); started by its Process loadKeysProc. Moved here out of the QML string."""
import subprocess, os, json, sys
def dbus_env():
    e = os.environ.copy()
    if not e.get('DBUS_SESSION_BUS_ADDRESS'):
        p = '/run/user/' + str(os.getuid()) + '/bus'
        if os.path.exists(p): e['DBUS_SESSION_BUS_ADDRESS'] = 'unix:path=' + p
    return e
env = dbus_env()
def store(key_name, val):
    p = subprocess.Popen(['secret-tool','store','--label','Copilot '+key_name,
        'service','copilot-panel','key',key_name],
        stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,env=env)
    p.communicate(input=val)
def lookup(key_name):
    r = subprocess.run(['secret-tool','lookup','service','copilot-panel','key',key_name],
        capture_output=True, text=True, env=env)
    return r.stdout.strip() if r.returncode == 0 else ''
# One-time migration from legacy JSON file
legacy = (__import__('os').path.expanduser('~/.config/quickshell/copilot/keys.json'))
if os.path.exists(legacy):
    try:
        d = json.load(open(legacy))
        for k,v in d.items():
            if v and not lookup(k): store(k, v)
        os.rename(legacy, legacy + '.migrated')
    except: pass
print(json.dumps({
    'claude':     lookup('claude-api-key'),
    'openai':     lookup('openai-api-key'),
    'perplexity': lookup('perplexity-api-key'),
    'gemini':     lookup('gemini-api-key'),
    'nvidia':     lookup('nvidia-api-key'),
    'openclaw':   lookup('openclaw-token'),
}))
sys.stdout.flush()
