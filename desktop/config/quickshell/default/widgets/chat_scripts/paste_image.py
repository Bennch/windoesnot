"""Part of the AI chat panel (CopilotPanel.qml); started by its Process pasteImageProc. Moved here out of the QML string."""
import subprocess, os, time
try:
    types = subprocess.run(['wl-paste', '--list-types'], capture_output=True, text=True, timeout=3).stdout.split()
    kind = next((t for t in types if t in ('image/png', 'image/jpeg', 'image/webp')), '')
    if kind:
        data = subprocess.run(['wl-paste', '--type', kind], capture_output=True, timeout=5).stdout
        folder = os.path.expanduser('~/.cache/windoesnot/chat-attach')
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, time.strftime('%Y%m%d-%H%M%S') + '.' + kind.split('/')[1].replace('jpeg', 'jpg'))
        open(path, 'wb').write(data)
        print(path)
except Exception:
    pass
