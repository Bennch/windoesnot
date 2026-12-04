"""Part of the AI chat panel (CopilotPanel.qml); started by its Process chatProc. Moved here out of the QML string."""
import sys, json, os, subprocess, tempfile
from curl_cfg import curl_cfg
provider = sys.argv[1]
model    = sys.argv[2]
api_key  = os.environ.get('WDN_API_KEY', '')
url      = sys.argv[4]
messages = json.loads(sys.stdin.read())
system_text = '\n\n'.join(m.get('content', '') for m in messages if m.get('role') == 'system').strip()
messages = [m for m in messages if m.get('role') != 'system']
def one(m):
    imgs = m.get('images') or []
    text = m.get('content', '')
    if not imgs or m['role'] != 'user':
        return {'role': m['role'], 'content': text}
    if provider == 'ollama':
        return {'role': 'user', 'content': text, 'images': [i['data'] for i in imgs]}
    if provider == 'claude':
        return {'role': 'user', 'content': [{'type': 'image', 'source': {'type': 'base64', 'media_type': i['mime'], 'data': i['data']}} for i in imgs] + [{'type': 'text', 'text': text or ' '}]}
    return {'role': 'user', 'content': [{'type': 'text', 'text': text or ' '}] + [{'type': 'image_url', 'image_url': {'url': 'data:' + i['mime'] + ';base64,' + i['data']}} for i in imgs]}
msgs = [one(m) for m in messages]
if provider in ('ollama', 'openai', 'perplexity', 'nvidia') and system_text:
    msgs = [{'role': 'system', 'content': system_text}] + msgs
if provider == 'ollama':
    body = {'model': model, 'stream': True, 'messages': msgs}
    hdrs = [('Content-Type', 'application/json')]
elif provider == 'claude':
    body = {'model': model, 'max_tokens': 4096, 'stream': True, 'messages': msgs}
    if system_text: body['system'] = system_text
    hdrs = [('Content-Type','application/json'),('x-api-key',api_key),('anthropic-version','2023-06-01')]
elif provider == 'gemini':
    contents = []
    for m in messages:
        role = 'model' if m['role'] == 'assistant' else 'user'
        parts = [{'text': m['content']}] + [{'inline_data': {'mime_type': i['mime'], 'data': i['data']}} for i in (m.get('images') or [])]
        contents.append({'role': role, 'parts': parts})
    body = {'contents': contents, 'generationConfig': {'maxOutputTokens': 4096}}
    if system_text: body['systemInstruction'] = {'parts': [{'text': system_text}]}
    hdrs = [('Content-Type','application/json')]
else:
    body = {'model': model, 'stream': True, 'messages': msgs}
    hdrs = [('Content-Type','application/json'),('Authorization','Bearer '+api_key)]
tf = tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False)
json.dump(body, tf); tf.close()
cfg_path = curl_cfg([h[0]+': '+h[1] for h in hdrs])
cmd = ['curl','-sS','-N','--max-time','1800','-X','POST',url,'-K',cfg_path,'--data-binary','@'+tf.name]
print('DEBUG: provider='+provider+' model='+model+' url='+url, file=sys.stderr, flush=True)
err_file = tempfile.NamedTemporaryFile(mode='w+', suffix='.err', delete=False)
err_path = err_file.name; err_file.close()
try:
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=open(err_path,'w'), bufsize=1)
    for raw in proc.stdout:
        line = raw.decode('utf-8','replace').rstrip('\r\n')
        if provider == 'ollama':
            if not line: continue
            try:
                c = json.loads(line)
                t = c.get('message',{}).get('content','')
                if t: sys.stdout.write(t); sys.stdout.flush()
                if c.get('done'): break
            except: pass
        elif provider == 'claude':
            if not line.startswith('data:'): continue
            try:
                c = json.loads(line[5:])
                if c.get('type')=='content_block_delta' and c['delta'].get('type')=='text_delta':
                    sys.stdout.write(c['delta']['text']); sys.stdout.flush()
            except: pass
        elif provider == 'gemini':
            if not line.startswith('data:'): continue
            p = line[5:].strip()
            if not p: continue
            try:
                c = json.loads(p)
                parts = c.get('candidates',[{}])[0].get('content',{}).get('parts',[])
                for part in parts:
                    t = part.get('text','')
                    if t: sys.stdout.write(t); sys.stdout.flush()
            except: pass
        else:
            if not line.startswith('data:'): continue
            p = line[5:].strip()
            if p=='[DONE]': break
            if not p: continue
            try:
                c = json.loads(p)
                if 'error' in c:
                    print('API_ERROR: '+str(c['error']), file=sys.stderr, flush=True)
                    break
                t = c['choices'][0]['delta'].get('content')
                if t: sys.stdout.write(t); sys.stdout.flush()
            except Exception as ex:
                print('PARSE_ERROR: '+str(ex)+' | line='+p[:100], file=sys.stderr, flush=True)
    proc.wait()
    if proc.returncode != 0:
        try:
            curl_err = open(err_path).read()
            print('CURL_ERROR (rc='+str(proc.returncode)+'): '+curl_err[:500], file=sys.stderr, flush=True)
        except: pass
except Exception as e:
    print('FEHLER: '+str(e), file=sys.stderr, flush=True)
finally:
    try: os.unlink(tf.name)
    except: pass
    try: os.unlink(cfg_path)
    except: pass
    try: os.unlink(err_path)
    except: pass
