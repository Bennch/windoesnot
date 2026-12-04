"""Part of the AI chat panel (CopilotPanel.qml); started by its Process exportSessionProc. Moved here out of the QML string."""
import sys, json, os, re, subprocess, time
sid = os.path.basename(sys.argv[1])
labels = {'user': sys.argv[2], 'assistant': sys.argv[3]}
try:
    data = json.load(open(os.path.expanduser('~/.config/quickshell/copilot/chats/') + sid + '.json', encoding='utf-8'))
    docs = subprocess.run(['xdg-user-dir', 'DOCUMENTS'], capture_output=True, text=True, timeout=5).stdout.strip() or os.path.expanduser('~/Documents')
    os.makedirs(docs, exist_ok=True)
    title = data.get('title') or 'Chat'
    safe = re.sub(r'[^\w .-]', '', title).strip()[:60] or 'Chat'
    path = os.path.join(docs, safe + ' - ' + time.strftime('%Y-%m-%d %H.%M') + '.md')
    lines = ['# ' + title, '']
    for m in data.get('messages', []):
        if m.get('role') in labels and m.get('content'):
            lines += ['## ' + labels[m['role']], '', m['content'], '']
    open(path, 'w', encoding='utf-8').write('\n'.join(lines))
    print(path)
except Exception as e:
    print('error:' + str(e))
