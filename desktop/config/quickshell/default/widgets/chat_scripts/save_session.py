"""Part of the AI chat panel (CopilotPanel.qml); started by its Process saveSessionProc. Moved here out of the QML string."""
import sys, json, os
data = json.loads(sys.stdin.read())
path = (__import__('os').path.expanduser('~/.config/quickshell/copilot/chats/')) + data['id'] + '.json'
os.makedirs(os.path.dirname(path), exist_ok=True)
tmp = path + '.tmp'
open(tmp, 'w', encoding='utf-8').write(json.dumps(data, ensure_ascii=False))
os.replace(tmp, path)
