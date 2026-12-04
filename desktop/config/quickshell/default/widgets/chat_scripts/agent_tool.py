"""Part of the AI chat panel (CopilotPanel.qml); started by its Process agentToolProc. Moved here out of the QML string."""
import sys, json, traceback
try:
    sys.path.insert(0, (__import__('os').path.expanduser('~/.config/quickshell/default/tools')))
    from ollama_tool_executor import OllamaToolExecutor
    model = sys.argv[1]
    messages = [{k: v for k, v in m.items() if k != 'images'} for m in json.loads(sys.stdin.read())]
    api_url = sys.argv[3]
    api_key = __import__('os').environ.get('WDN_API_KEY', '')
    language = sys.argv[5]
    executor = OllamaToolExecutor(model=model, api_url=api_url, api_key=api_key)
    result = executor.run(messages=messages, language=language)
    print(json.dumps(result, ensure_ascii=False))
except Exception as e:
    error_result = {'success': False, 'error': str(e), 'traceback': traceback.format_exc()}
    print(json.dumps(error_result, ensure_ascii=False))
