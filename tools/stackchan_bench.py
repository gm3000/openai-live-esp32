#!/usr/bin/env python3
"""Run the local QVGA benchmark. Only emit whitelisted numeric summaries."""
import argparse
import re
import time

import serial


def run(port, mode):
    with serial.Serial(port=None, baudrate=115200, timeout=.25, exclusive=True) as device:
        device.dtr = device.rts = False
        device.port = port
        device.open()
        device.reset_input_buffer()
        device.write(('\nbench '+mode+'\n').encode('ascii'))
        if mode == 'stop':
            return
        deadline = time.monotonic() + (54 if mode == 'speech' else 24)
        started = False
        try:
            while time.monotonic() < deadline:
                line = device.readline().decode('ascii','ignore')
                message = re.search(r'CamBench: ([a-zA-Z0-9_= ]+)',line)
                if not message:
                    continue
                data = message.group(1).strip()
                print(data,flush=True)
                if data == 'busy':
                    raise SystemExit('A benchmark is already running')
                if data.startswith('begin '):
                    started = True
                if data.startswith('phase=') and ' us=' in data:
                    row = dict(field.split('=') for field in data.split())
                    if row['phase'] != 'base':
                        print('throughput_fps=%.2f' % (int(row['frames'])*1e6/int(row['us'])),flush=True)
                if data.startswith('end '):
                    started = False
                    if 'result=ok ' not in data:
                        raise SystemExit('Benchmark aborted')
                    return
            raise SystemExit('Timeout waiting for CamBench')
        finally:
            if started:
                device.write(b'\nbench stop\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode',choices=('idle','live','speech','stop'))
    parser.add_argument('--port',default='/dev/cu.usbmodem22201')
    args = parser.parse_args()
    run(args.port,args.mode)
