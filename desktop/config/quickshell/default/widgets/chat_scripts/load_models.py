"""Part of the AI chat panel (CopilotPanel.qml); started by its Process loadModelsProc. Moved here out of the QML string."""
import json, subprocess, sys
urls = json.loads(sys.argv[1])
all_models = []
results = []
for url in urls:
    try:
        # Normalize URL - strip whitespace and ensure http://
        url = url.strip()
        if not url.startswith('http://') and not url.startswith('https://'):
            url = 'http://' + url
        # Ensure port is present
        if ':' not in url.split('//')[1]:
            url = url + ':11434'
        full_url = url.rstrip('/') + '/api/tags'
        print(f'Checking {full_url}', file=sys.stderr)
        r = subprocess.check_output(['curl', '-sf', '--max-time', '4', full_url], stderr=subprocess.DEVNULL)
        models = json.loads(r).get('models', [])
        for m in models:
            sz = m.get('size', 0)
            sz_gb = round(sz / 1e9, 1) if sz > 1e8 else round(sz / 1e6)
            sz_str = str(sz_gb) + ' GB' if sz > 1e8 else str(sz_gb) + ' MB'
            fam = m.get('details', {}).get('family', '')
            all_models.append({'name': m['name'], 'size': sz_str, 'family': fam, 'url': url})
        results.append({'url': url, 'status': 'ok', 'count': len(models)})
    except Exception as e:
        print(f'Error checking {url}: {e}', file=sys.stderr)
        results.append({'url': url, 'status': 'error'})
print(json.dumps({'models': all_models, 'results': results}))
