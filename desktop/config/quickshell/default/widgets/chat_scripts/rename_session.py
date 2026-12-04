"""Part of the AI chat panel (CopilotPanel.qml); started by its Process renameSessionProc. Moved here out of the QML string."""
import sys, json, os
d = json.loads(sys.stdin.read())
path = os.path.expanduser('~/.config/quickshell/copilot/chats/') + os.path.basename(d['id']) + '.json'
try:
    data = json.load(open(path, encoding='utf-8'))
    data['title'] = d['title']
    open(path + '.tmp', 'w', encoding='utf-8').write(json.dumps(data, ensure_ascii=False))
    os.replace(path + '.tmp', path)
except Exception as e:
    print('error:' + str(e))
