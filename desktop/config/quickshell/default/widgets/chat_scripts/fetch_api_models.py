"""Part of the AI chat panel (CopilotPanel.qml); started by its Process fetchApiModelsProc. Moved here out of the QML string."""
import sys, os, json, urllib.request
provider = sys.argv[1]
api_key  = os.environ.get('WDN_API_KEY', '')
if provider == 'claude':
    url = 'https://api.anthropic.com/v1/models'
    req = urllib.request.Request(url, headers={'x-api-key': api_key, 'anthropic-version': '2023-06-01'})
elif provider == 'openai':
    url = 'https://api.openai.com/v1/models'
    req = urllib.request.Request(url, headers={'Authorization': 'Bearer ' + api_key})
elif provider == 'gemini':
    url = 'https://generativelanguage.googleapis.com/v1beta/models?key=' + api_key
    req = urllib.request.Request(url)
elif provider == 'nvidia':
    url = 'https://integrate.api.nvidia.com/v1/models'
    req = urllib.request.Request(url, headers={'Authorization': 'Bearer ' + api_key})
else:
    print(json.dumps({'provider': provider, 'models': []})); sys.exit(0)
try:
    with urllib.request.urlopen(req) as r:
        raw = json.load(r)
    EXCLUDE = ('realtime', 'audio', 'tts', 'whisper', 'dall-e', 'embedding', 'instruct', 'moderation', 'search')
    if provider == 'claude':
        ids = [m['id'] for m in raw.get('data',[]) if 'claude' in m.get('id','')]
    elif provider == 'openai':
        def ok(mid):
            if any(x in mid for x in EXCLUDE): return False
            return mid.startswith(('gpt-4', 'gpt-3.5', 'o1', 'o3', 'o4'))
        ids = sorted([m['id'] for m in raw.get('data',[]) if ok(m.get('id',''))], reverse=True)[:12]
    elif provider == 'gemini':
        ids = [m['name'].replace('models/','') for m in raw.get('models',[]) if 'generateContent' in m.get('supportedGenerationMethods',[])]
        ids = [i for i in ids if 'gemini' in i and 'exp' not in i][:8]
    elif provider == 'nvidia':
        all_ids = [m['id'] for m in raw.get('data',[])]
        print(json.dumps({'debug': 'nvidia_total_models', 'count': len(all_ids)}), file=sys.stderr)
        EXCLUDE_KW = ['embedding', 'vision', 'nv-embed', 'rerank', 'sd3', 'flux', 'stable-diffusion']
        PRIORITY = ['llama', 'nemotron', 'mistral', 'deepseek', 'gemma', 'qwen', 'phi', 'kimi', 'minimax', 'glm']
        def ok(mid):
            ml = mid.lower()
            if any(x in ml for x in EXCLUDE_KW): return False
            return True
        def sort_key(mid):
            for idx, kw in enumerate(PRIORITY):
                if kw in mid.lower(): return (idx, mid)
            return (99, mid)
        filtered = [i for i in all_ids if ok(i)]
        ids = sorted(filtered, key=sort_key)
        print(json.dumps({'debug': 'nvidia_filtered', 'count': len(ids), 'samples': ids[:5]+['...']+ids[-3:] if len(ids)>8 else ids}), file=sys.stderr)
    else:
        ids = []
    print(json.dumps({'provider': provider, 'models': ids}))
except Exception as e:
    print(json.dumps({'provider': provider, 'models': [], 'error': str(e)}))
sys.stdout.flush()
