"""Part of the AI chat panel (CopilotPanel.qml); started by its Process pairOpenclawProc. Moved here out of the QML string."""
import asyncio, websockets, json, sys, uuid, socket
async def pair():
    url = sys.argv[1]
    try:
        print(f'Connecting to {url}...', file=sys.stderr)
        async with await asyncio.wait_for(websockets.connect(url), timeout=10) as ws:
            # Get challenge
            response = await asyncio.wait_for(ws.recv(), timeout=10)
            data = json.loads(response)
            print(f'Received challenge: {data}', file=sys.stderr)
            
            if data.get('type') == 'event' and data.get('event') == 'connect.challenge':
                nonce = data.get('payload', {}).get('nonce')
                device_id = str(uuid.uuid4())
                
                # Step 1: Send connect request (handshake)
                connect_id = str(uuid.uuid4())
                connect_msg = {
                    'type': 'req',
                    'id': connect_id,
                    'method': 'connect',
                    'params': {
                        'minProtocol': 1,
                        'maxProtocol': 1,
                        'role': 'node',
                        'device': {
                            'id': device_id,
                            'name': 'QuickShell',
                            'platform': 'linux',
                            'hostname': socket.gethostname()
                        }
                    }
                }
                await ws.send(json.dumps(connect_msg))
                print('Sent connect request...', file=sys.stderr)
                
                # Get connect response
                response = await asyncio.wait_for(ws.recv(), timeout=10)
                data = json.loads(response)
                print(f'Connect response: {data}', file=sys.stderr)
                
                if data.get('type') == 'res' and data.get('id') == connect_id and data.get('ok'):
                    # Step 2: Send pairing request
                    pair_id = str(uuid.uuid4())
                    pair_msg = {
                        'type': 'req',
                        'id': pair_id,
                        'method': 'node.pair.request',
                        'params': {}
                    }
                    await ws.send(json.dumps(pair_msg))
                    print('Sent pairing request, waiting for approval...', file=sys.stderr)
                    
                    # Wait for pairing response and events
                    while True:
                        response = await asyncio.wait_for(ws.recv(), timeout=300)
                        data = json.loads(response)
                        print(f'Received: {data}', file=sys.stderr)
                        
                        if data.get('type') == 'res' and data.get('id') == pair_id:
                            if data.get('ok'):
                                print('Pairing request accepted, waiting for approval...', file=sys.stderr)
                            else:
                                error = str(data.get('error', 'Request failed'))
                                print(json.dumps({'url': url, 'status': 'error', 'error': error}))
                                break
                        
                        elif data.get('type') == 'event':
                            event = data.get('event')
                            payload = data.get('payload', {})
                            
                            if event == 'node.pair.resolved' and payload.get('approved'):
                                token = payload.get('token')
                                if token:
                                    print(json.dumps({'url': url, 'status': 'success', 'token': token}))
                                    break
                            elif event == 'node.pair.resolved' and not payload.get('approved'):
                                print(json.dumps({'url': url, 'status': 'error', 'error': 'Pairing rejected by user'}))
                                break
                else:
                    error = str(data.get('error', 'Connect failed'))
                    print(json.dumps({'url': url, 'status': 'error', 'error': error}))
            else:
                print(json.dumps({'url': url, 'status': 'error', 'error': 'No challenge received'}))
    except asyncio.TimeoutError:
        print(json.dumps({'url': url, 'status': 'error', 'error': 'Timeout - no approval within 5 minutes'}))
    except Exception as e:
        print(json.dumps({'url': url, 'status': 'error', 'error': str(e)}))

asyncio.run(pair())
