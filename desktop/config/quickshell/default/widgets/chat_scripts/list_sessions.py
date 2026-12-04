"""Part of the AI chat panel (CopilotPanel.qml); started by its Process listSessionsProc. Moved here out of the QML string."""
import json, os, glob
d = (__import__('os').path.expanduser('~/.config/quickshell/copilot/chats'))
result = []
for p in sorted(glob.glob(d + '/*.json'), key=os.path.getmtime, reverse=True):
    try:
        s = json.load(open(p, encoding='utf-8'))
        result.append({'id': s['id'], 'title': s.get('title',''), 'provider': s.get('provider','ollama'), 'model': s.get('model','')})
    except: pass
print(json.dumps(result))
