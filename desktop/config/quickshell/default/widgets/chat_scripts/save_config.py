"""Part of the AI chat panel (CopilotPanel.qml); started by its Process saveConfigProc. Moved here out of the QML string."""
import json, os, sys
cfg = (__import__('os').path.expanduser('~/.config/quickshell/copilot/config.json'))
os.makedirs(os.path.dirname(cfg), exist_ok=True)
data = json.loads(sys.argv[1])
with open(cfg, 'w', encoding='utf-8') as f:
    json.dump(data, f, indent=2)
print('ok')
