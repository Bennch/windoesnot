"""Part of the AI chat panel (CopilotPanel.qml); started by its Process attachProc. Moved here out of the QML string."""
import sys, json, os, base64, mimetypes, urllib.parse
IMAGES = ('image/png', 'image/jpeg', 'image/webp', 'image/gif')
out = []
for raw in json.loads(sys.stdin.read())['paths']:
    path = urllib.parse.unquote(raw[7:]) if raw.startswith('file://') else raw
    name = os.path.basename(path)
    try:
        size = os.path.getsize(path)
        mime = mimetypes.guess_type(path)[0] or ''
        if mime in IMAGES:
            if size > 6 * 1024 * 1024: out.append({'name': name, 'error': 'big'}); continue
            out.append({'name': name, 'kind': 'image', 'mime': mime, 'data': base64.b64encode(open(path, 'rb').read()).decode()})
        else:
            data = open(path, 'rb').read(400 * 1024 + 1)
            if len(data) > 400 * 1024: out.append({'name': name, 'error': 'big'}); continue
            if b'\x00' in data[:8192]: out.append({'name': name, 'error': 'binary'}); continue
            out.append({'name': name, 'kind': 'text', 'mime': 'text/plain', 'text': data.decode('utf-8', 'replace')})
    except OSError:
        out.append({'name': name, 'error': 'read'})
print(json.dumps(out))
