"""Part of the AI chat panel (CopilotPanel.qml); started by its Process loadSessionProc. Moved here out of the QML string."""
import sys, json, os
path = (__import__('os').path.expanduser('~/.config/quickshell/copilot/chats/')) + os.path.basename(sys.argv[1]) + '.json'
try:
    data = json.load(open(path, encoding='utf-8'))
    print(json.dumps(data))
except Exception as e:
    print(json.dumps({'messages': [], 'error': str(e)}))
sys.stdout.flush()
