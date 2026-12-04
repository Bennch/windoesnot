"""Part of the AI chat panel (CopilotPanel.qml); started by its Process saveKeyProc. Moved here out of the QML string."""
import subprocess, os, sys
key_name  = sys.argv[1]
key_value = sys.argv[2]
e = os.environ.copy()
if not e.get('DBUS_SESSION_BUS_ADDRESS'):
    p = '/run/user/' + str(os.getuid()) + '/bus'
    if os.path.exists(p): e['DBUS_SESSION_BUS_ADDRESS'] = 'unix:path=' + p
proc = subprocess.Popen(
    ['secret-tool', 'store', '--label', 'Copilot ' + key_name,
     'service', 'copilot-panel', 'key', key_name],
    stdin=subprocess.PIPE, stdout=subprocess.PIPE,
    stderr=subprocess.PIPE, text=True, env=e)
out, err = proc.communicate(input=key_value)
if proc.returncode == 0:
    print('ok')
else:
    print('error:' + (err.strip() or 'secret-tool fehlgeschlagen'))
sys.stdout.flush()
