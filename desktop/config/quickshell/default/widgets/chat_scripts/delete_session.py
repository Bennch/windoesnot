"""Part of the AI chat panel (CopilotPanel.qml); started by its Process deleteSessionProc. Moved here out of the QML string."""
import sys, os
path = (__import__('os').path.expanduser('~/.config/quickshell/copilot/chats/')) + os.path.basename(sys.argv[1]) + '.json'
try: os.remove(path)
except: pass
