"""One paired hybrid offer per connection. No audio or tool traffic."""
import http.client
import json
import struct
import time

from host import signal_offer

MAX_BODY = 16384
CHUNK = 956


def records(tag, data):
    if not 0 < len(data) <= MAX_BODY:
        raise ValueError('Invalid document length')
    for index, pos in enumerate(range(0, len(data), CHUNK)):
        head = struct.pack('!cHB', tag, len(data), index)
        yield head + data[pos:pos+CHUNK].ljust(CHUNK, b'\0')


def read_document(stream, channel, kind, tag, timeout):
    deadline = time.monotonic() + timeout
    result = bytearray()
    total = None
    for index in range((MAX_BODY+CHUNK-1)//CHUNK):
        packet = stream.recv(deadline-time.monotonic())
        decoded = channel.unpack(packet) if packet else None
        if not decoded or decoded[0] != kind or len(decoded[1]) != 960:
            raise ValueError('Missing record')
        data = decoded[1]
        label, length, number = struct.unpack_from('!cHB', data)
        if (label != tag or number != index or not 0 < length <= MAX_BODY
                or total not in (None, length)):
            raise ValueError('Invalid record')
        total = length
        result.extend(data[4:])
        if len(result) >= total:
            if any(result[total:]):
                raise ValueError('Invalid padding')
            return bytes(result[:total])
    raise ValueError('Incomplete document')


def transport(message):
    value = message['transport']
    sdp = value['sdp']
    if (value['type'] != 'webrtc' or not isinstance(sdp, str)
            or not sdp.startswith('v=0') or not 0 < len(sdp.encode()) <= 8192
            or '\x00' in sdp):
        raise ValueError('Invalid SDP')
    return {'type':'webrtc', 'sdp':sdp}


BASE = frozenset(('set_expression', 'get_head_pose'))
TRACKING = BASE | {'set_tracking'}
MOTION = TRACKING | {'set_actions', 'look_at', 'center_head'}
FULL = MOTION | {'capture_photo'}


def valid_tools(tools):
    """Accept complete firmware profiles only. Hosted search takes no options."""
    if not isinstance(tools, list):
        return False
    names = set()
    search = False
    for tool in tools:
        if tool == {'type': 'web_search'} and not search:
            search = True
            continue
        if not isinstance(tool, dict) or tool.get('type') != 'function':
            return False
        name = tool.get('name')
        if not isinstance(name, str) or name in names or name not in FULL:
            return False
        names.add(name)
    return names == FULL if search else names in (BASE, TRACKING, MOTION)


def checked_offer(body):
    doc = json.loads(body)
    session = doc['session']
    delegation = session['delegation']
    responses = delegation['responses']
    tools = responses['tools']
    if (session['model'] != 'gpt-live-1.1' or delegation['type'] != 'responses'
            or responses['model'] != 'gpt-6-luna' or not valid_tools(tools)):
        raise ValueError('Unexpected hybrid configuration')
    # Rebuild the fixed session envelope; no caller-supplied endpoint or headers.
    config = dict(model='gpt-live-1.1', audio={'output': {'voice':'marin'}},
                  wake_policy={'type':'speech'}, idle_timeout_s=30,
                  instructions=session['instructions'],
                  delegation=dict(type='responses', responses=dict(
                      model='gpt-6-luna', instructions=responses['instructions'],
                      tools=tools, tool_choice='auto', parallel_tool_calls=False)))
    return json.dumps(dict(session=config, transport=transport(doc)),
                      separators=(',',':'), ensure_ascii=False).encode()


def answer_only(body):
    if len(body) > MAX_BODY:
        raise ValueError('Oversized answer')
    doc = json.loads(body)
    session_id = doc['session']['id']
    if not isinstance(session_id, str) or not 0 < len(session_id.encode()) < 128:
        raise ValueError('Invalid session id')
    # The embedded SDK consumes only these fields. Never relay secrets or API errors.
    return json.dumps(dict(session={'id':session_id}, transport=transport(doc)),
                      separators=(',',':')).encode()


def exchange(stream, channel, kind, create=signal_offer):
    start = time.monotonic()
    try:
        offer = checked_offer(read_document(stream, channel, kind, b'O', 5))
        answer = answer_only(create(offer))
        for record in records(b'A', answer):
            stream.send(channel.pack(kind, record))
        print('Hybrid signaling complete ms=%d' % ((time.monotonic()-start)*1000), flush=True)
    except (KeyError, TypeError, ValueError, RuntimeError, OSError, http.client.HTTPException) as exc:
        print('Hybrid signaling failed', type(exc).__name__, flush=True)
