"""Part of the AI chat panel (CopilotPanel.qml); started by its Process loadConfigProc. Moved here out of the QML string."""
import json, os
cfg = (__import__('os').path.expanduser('~/.config/quickshell/copilot/config.json'))
if os.path.exists(cfg):
    d = json.load(open(cfg, encoding='utf-8'))
    print(json.dumps(d))
else:
    print(json.dumps({'ollamaUrls': ['http://localhost:11434'], 'openclawUrls': []}))
