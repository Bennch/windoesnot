"""Part of the AI chat panel (CopilotPanel.qml); started by its Process limitProbeProc. Moved here out of the QML string."""
import json, subprocess, sys, tempfile, os
from curl_cfg import curl_cfg
provider, model = sys.argv[1:3]
api_key = os.environ.get('WDN_API_KEY', '')
if provider == 'claude':
    url = 'https://api.anthropic.com/v1/messages'
    headers = [('content-type','application/json'), ('x-api-key', api_key), ('anthropic-version','2023-06-01')]
    body = {'model': model, 'max_tokens': 1, 'messages': [{'role':'user','content':'ping'}]}
elif provider == 'openai':
    headers = [('content-type','application/json'), ('authorization', 'Bearer ' + api_key)]
    if model.startswith('gpt-'):
        url = 'https://api.openai.com/v1/chat/completions'
        body = {'model': model, 'messages': [{'role': 'user', 'content': 'ping'}], 'max_completion_tokens': 16}
    else:
        url = 'https://api.openai.com/v1/responses'
        body = {'model': model, 'input': 'ping', 'max_output_tokens': 64}
        if 'deep-research' in model:
            body['background'] = True
            body['tools'] = [{'type': 'web_search_preview'}]
            body['max_tool_calls'] = 1
elif provider == 'nvidia':
    url = 'https://integrate.api.nvidia.com/v1/chat/completions'
    headers = [('content-type','application/json'), ('authorization', 'Bearer ' + api_key)]
    body = {'model': model, 'messages': [{'role': 'user', 'content': 'ping'}], 'max_tokens': 16}
else:
    print(json.dumps({}))
    sys.exit(0)
tf = tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False)
json.dump(body, tf)
tf.close()
body_path = tf.name + '.out'
cfg_path = curl_cfg([f'{k}: {v}' for k, v in headers])
cmd = ['curl', '-sS', '-D', '-', '-o', body_path, '-X', 'POST', url, '--max-time', '12', '-K', cfg_path]
cmd += ['--data-binary', '@' + tf.name, '-w', '\nSTATUS:%{http_code}']
result = {'status': 0}
try:
    raw = subprocess.run(cmd, capture_output=True, text=True)
    text = (raw.stdout or '')
    header_block = text.split('STATUS:', 1)[0]
    status_str = text.split('STATUS:', 1)[1].strip() if 'STATUS:' in text else '0'
    result['status'] = int(status_str) if status_str.isdigit() else 0
    try:
        result['body'] = open(body_path, 'r', encoding='utf-8', errors='replace').read().strip()[:300]
    except:
        result['body'] = ''
    headers_out = {}
    for line in header_block.splitlines():
        if ':' not in line:
            continue
        k, v = line.split(':', 1)
        headers_out[k.strip().lower()] = v.strip()
    result['retry_after'] = int(headers_out.get('retry-after', '0') or '0') if (headers_out.get('retry-after', '0') or '0').isdigit() else 0
    def resolve_reset(raw):
        import re as _re, time as _t
        if not raw: return ''
        raw = raw.strip()
        if _re.match(r'^\d{10}$', raw): return str(int(raw)*1000)
        if _re.match(r'^\d{13}$', raw): return raw
        if 'T' in raw or (len(raw) > 8 and '-' in raw): return raw
        total_ms = 0
        for m in _re.finditer(r'(\d+(?:\.\d+)?)(ms|s|m|h|d)', raw):
            n, u = float(m.group(1)), m.group(2)
            total_ms += n if u=='ms' else n*1000 if u=='s' else n*60000 if u=='m' else n*3600000 if u=='h' else n*86400000
        return str(int(_t.time()*1000 + total_ms)) if total_ms > 0 else raw
    if provider == 'claude':
        result['request_limit'] = int(headers_out.get('anthropic-ratelimit-requests-limit', '0') or '0')
        result['request_remaining'] = int(headers_out.get('anthropic-ratelimit-requests-remaining', '0') or '0')
        result['request_reset'] = headers_out.get('anthropic-ratelimit-requests-reset', '')
        result['token_limit'] = int(headers_out.get('anthropic-ratelimit-tokens-limit', '0') or '0')
        result['token_remaining'] = int(headers_out.get('anthropic-ratelimit-tokens-remaining', '0') or '0')
        result['token_reset'] = headers_out.get('anthropic-ratelimit-tokens-reset', '')
        result['input_token_limit'] = int(headers_out.get('anthropic-ratelimit-input-tokens-limit', '0') or '0')
        result['input_token_remaining'] = int(headers_out.get('anthropic-ratelimit-input-tokens-remaining', '0') or '0')
        result['input_token_reset'] = headers_out.get('anthropic-ratelimit-input-tokens-reset', '')
        result['output_token_limit'] = int(headers_out.get('anthropic-ratelimit-output-tokens-limit', '0') or '0')
        result['output_token_remaining'] = int(headers_out.get('anthropic-ratelimit-output-tokens-remaining', '0') or '0')
        result['output_token_reset'] = headers_out.get('anthropic-ratelimit-output-tokens-reset', '')
        result['debug'] = 'provider=' + provider + ' model=' + model + ' status=' + str(result['status']) + ' retry=' + str(result['retry_after']) + ' | req=' + headers_out.get('anthropic-ratelimit-requests-remaining', '?') + '/' + headers_out.get('anthropic-ratelimit-requests-limit', '?') + ' reset=' + headers_out.get('anthropic-ratelimit-requests-reset', '') + ' | tok=' + headers_out.get('anthropic-ratelimit-tokens-remaining', '?') + '/' + headers_out.get('anthropic-ratelimit-tokens-limit', '?') + ' reset=' + headers_out.get('anthropic-ratelimit-tokens-reset', '') + ' | in=' + headers_out.get('anthropic-ratelimit-input-tokens-remaining', '?') + '/' + headers_out.get('anthropic-ratelimit-input-tokens-limit', '?') + ' reset=' + headers_out.get('anthropic-ratelimit-input-tokens-reset', '') + ' | out=' + headers_out.get('anthropic-ratelimit-output-tokens-remaining', '?') + '/' + headers_out.get('anthropic-ratelimit-output-tokens-limit', '?') + ' reset=' + headers_out.get('anthropic-ratelimit-output-tokens-reset', '')
    elif provider == 'openai':
        result['request_limit'] = int(headers_out.get('x-ratelimit-limit-requests', '0') or '0')
        result['request_remaining'] = int(headers_out.get('x-ratelimit-remaining-requests', '0') or '0')
        result['request_reset'] = resolve_reset(headers_out.get('x-ratelimit-reset-requests', ''))
        result['token_limit'] = int(headers_out.get('x-ratelimit-limit-tokens', '0') or '0')
        result['token_remaining'] = int(headers_out.get('x-ratelimit-remaining-tokens', '0') or '0')
        result['token_reset'] = resolve_reset(headers_out.get('x-ratelimit-reset-tokens', ''))
        result['debug'] = 'provider=' + provider + ' model=' + model + ' status=' + str(result['status']) + ' retry=' + str(result['retry_after']) + ' | req=' + headers_out.get('x-ratelimit-remaining-requests', '?') + '/' + headers_out.get('x-ratelimit-limit-requests', '?') + ' reset=' + headers_out.get('x-ratelimit-reset-requests', '') + ' | tok=' + headers_out.get('x-ratelimit-remaining-tokens', '?') + '/' + headers_out.get('x-ratelimit-limit-tokens', '?') + ' reset=' + headers_out.get('x-ratelimit-reset-tokens', '') + (' | body=' + result.get('body', '') if result['status'] >= 400 else '')
    print(json.dumps(result))
except Exception as e:
    print(json.dumps({'status': 0, 'error': str(e)}))
finally:
    try:
        os.unlink(tf.name)
    except:
        pass
    try:
        os.unlink(body_path)
    except:
        pass
    try:
        os.unlink(cfg_path)
    except:
        pass
