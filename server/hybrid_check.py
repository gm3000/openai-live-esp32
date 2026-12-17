"""A silent Live probe. Run explicitly on the Mac mini. Uses one API session."""
import ctypes as C
import json
import secrets
import socket
import threading
import time

import broker
import host
import lan
import robot


def via_pairing(body, social=False):
    secret = lan.key()
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        listener.listen(1)
        worker = threading.Thread(target=lan.serve,
                                  args=(listener,'127.0.0.1',secret,True,social,social),daemon=True)
        worker.start()
        with socket.create_connection(listener.getsockname(), timeout=3) as sock:
            stream = lan.Stream(sock)
            nonce = secrets.token_bytes(16)
            stream.send(lan.sign(secret,b'H'+nonce))
            challenge = stream.recv(3)
            if not challenge or not lan.valid(secret,challenge,b'A'+nonce,65):
                raise RuntimeError('Pairing failed')
            ch = lan.Channel(secret,challenge[1:33],False)
            try:
                stream.send(ch.pack(lan.SIGNAL))
                for record in broker.records(b'O',body):
                    stream.send(ch.pack(lan.EVENT,record))
                answer = broker.read_document(stream,ch,lan.EVENT,b'A',25)
            finally:
                ch.close()
        worker.join(2)
        if worker.is_alive():
            raise RuntimeError('Relay is still active')
        return answer


def probe(template=None, perception=False, social=False, gestures=False, multimodal=False):
    gestures |= multimodal
    observer = None
    lib = host.native()
    cb = host.SINK(lambda *_: None)
    tools = [robot.EXPRESSION,dict(host.TOOLS[0],name='get_head_pose',description='Read head pose.')]
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as route:
        route.connect(('api.openai.com',443))
        ip = route.getsockname()[0].encode()
    try:
        body = C.create_string_buffer(16385)
        host.check(lib.sc_open(cb,ip,b'Speak Mandarin briefly.',json.dumps(tools).encode(),
                               body,len(body)),'offer')
        offer = body.value
        if template is not None:
            # Use the firmware SDK's actual session envelope with the probe's own SDP.
            doc = json.loads(offer)
            doc['session'] = template['session']
            offer = json.dumps(doc, separators=(',', ':')).encode()
            broker.checked_offer(offer)
        answer = via_pairing(offer, social or gestures)
        host.check(lib.sc_answer(answer,len(answer)),'answer')
        print('Relay disconnected before WebRTC handshake',flush=True)
        start = time.monotonic()
        sent = 0
        simulated = False
        closing = False
        while time.monotonic()-start < (32 if social else 22):
            state = lib.sc_poll()
            if state < 0:
                raise RuntimeError('Peer failure')
            if state == host.ACTIVE and not closing:
                if not sent:
                    began = time.monotonic()
                    if perception or social or gestures:
                        from sideband import Observer, Budget
                        observer = Observer(json.loads(answer)['session']['id'], Budget(gestures, multimodal) if social or gestures else None)
                if time.monotonic()-began >= sent*.02:
                    host.check(lib.sc_mic(bytes(960),960,sent*960),'silent mic')
                    sent += 1
                if observer:
                    now = time.monotonic()
                    if gestures:
                        if sent >= 101 and not simulated:
                            simulated = True
                            if multimodal:
                                # Synthetic partial thumb, a missed sample and a second hand.
                                thumb = [(60,20),(52,28),(50,40),(50,48)]
                                for x in (55,60,65,69):
                                    thumb.extend([(x,34),(x,41),(x,35)])
                                thumb[12] = thumb[15] = None
                                for i in range(4):
                                    at = now-(3-i)*.25
                                    hands = [] if i == 1 else [thumb,[None]*16]
                                    observer.observe(1, at, (0,0))
                                    observer.scene_update(at, (0,0), (45,0), ('hands', at, hands))
                            else:
                                for i, yaw in enumerate((0, 0, -18, 2, 17)):
                                    observer.observe(1, now-(4-i)*.2, (0, yaw))
                    else:
                        observer.observe(int(not social or not 3 <= now-began < 12), now)
                if sent >= (800 if social else 100) and (
                        not observer or observer.confirmed.is_set() or sent >= 900):
                    host.check(lib.sc_close(),'close')
                    closing = True
            if state == host.CLOSED:
                rx = host.stats(lib)['rx']
                if social and observer and not observer.social_ack.is_set():
                    raise RuntimeError('Missing social acknowledgement')
                if observer and not observer.confirmed.is_set():
                    raise RuntimeError('Missing Sideband acknowledgement')
                if closing and rx:
                    print('Hybrid probe closed, silent tx=%d rx=%d' % (sent,rx))
                    return
                raise RuntimeError('No media')
            time.sleep(.001)
        raise RuntimeError('WebRTC timeout')
    finally:
        if observer:
            observer.close()
        lib.sc_free()


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--offer', type=argparse.FileType('r'))
    parser.add_argument('--perception', action='store_true')
    parser.add_argument('--social', action='store_true')
    parser.add_argument('--gestures', action='store_true')
    parser.add_argument('--multimodal', action='store_true')
    args = parser.parse_args()
    probe(json.load(args.offer) if args.offer else None, args.perception, args.social, args.gestures, args.multimodal)
