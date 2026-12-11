import argparse
import json
import sqlite3
import sys
from pathlib import Path

from .audio.service import verify_export
from .handoff.service import Desk
from .transport.contracts import ACTIONS
from .transport.service import bench, demo, replay, serve


def main():
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, 'reconfigure', None)
        if reconfigure is not None:
            try:
                reconfigure(encoding='utf-8')
            except (ValueError, OSError):
                pass
    parser = argparse.ArgumentParser(description='Station audio evidence desk')
    parser.add_argument('--db', default='baytape.sqlite')
    commands = parser.add_subparsers(dest='action', required=True)
    for action in ACTIONS:
        command = commands.add_parser(action)
        command.add_argument('payload', help='JSON object or @file')
        if action in ('get', 'play', 'preview', 'issue'):
            command.add_argument('--wav-out', type=Path, help='write a WAV file')
    commands.add_parser('demo')
    commands.add_parser('bench').add_argument('--size', type=int, default=32)
    fuzz = commands.add_parser('fault-replay')
    fuzz.add_argument('--seed', type=int, default=23)
    fuzz.add_argument('--size', type=int, default=12)
    server = commands.add_parser('serve')
    server.add_argument('--host', default='127.0.0.1')
    server.add_argument('--port', type=int, default=8080)
    options = parser.parse_args()
    try:
        if options.action == 'serve':
            serve(options.db, options.host, options.port)
            return
        if options.action == 'demo':
            result = demo()
        elif options.action == 'bench':
            result = bench(options.size)
        elif options.action == 'fault-replay':
            result = replay(options.seed, options.size)
        else:
            payload = options.payload
            if payload.startswith('@'):
                payload = Path(payload[1:]).read_text(encoding='utf-8')
            desk = Desk(options.db)
            try:
                result = desk.apply(options.action, json.loads(payload))
            finally:
                desk.close()
            output = getattr(options, 'wav_out', None)
            if output:
                verify_export(result['wav'], result['audio'], output)
        print(json.dumps(result))
    except (ValueError, OSError, sqlite3.Error) as error:
        parser.exit(2, f'{error}\n')


if __name__ == '__main__':
    main()
