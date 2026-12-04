"""Native desktop entry point, with an explicit headless service for diagnostics and isolated tests."""
import argparse
import logging
from pathlib import Path
import sqlite3
import sys

from meloshelf.application.webapp import create_server

STARTUP_NOTICE = 'Files are moved only after you confirm; each one is verified at its destination before its original is removed.'


def main(argv=None):
    parser=argparse.ArgumentParser(description='MeloShelf — local-first music organizer')
    parser.add_argument('--desktop', action='store_true',help='Use the native WebView2 desktop (the default)')
    parser.add_argument('--no-browser',action='store_true',help='Run only an isolated headless local service')
    parser.add_argument('--port',type=int,default=0,help='Loopback port; default random')
    parser.add_argument('--db',type=Path,default=None,help='Alternative local SQLite library path')
    args=parser.parse_args(argv)
    if args.port<0 or args.port>65535:parser.error('Invalid port')
    if not args.no_browser:
        from meloshelf.launcher import main as native_main
        native_args = ['--port', str(args.port)]
        if args.db:
            native_args += ['--db', str(args.db)]
        return native_main(native_args)
    logging.basicConfig(level=logging.INFO,stream=sys.stderr,
                        format='time=%(asctime)s level=%(levelname)s logger=%(name)s %(message)s')
    try:server=create_server(db_path=args.db,port=args.port)
    except sqlite3.Error as exc:
        print(f'MeloShelf cannot open its library database: {exc}',file=sys.stderr)
        return 2
    url=f'http://127.0.0.1:{server.server_address[1]}/'
    print(f'MeloShelf 0.4.0 · local interface: {url}',flush=True)
    print(STARTUP_NOTICE,flush=True)
    from meloshelf.application.config import startup_diagnostics
    for line in startup_diagnostics(server.config):
        print(line,flush=True)
    try:server.serve_forever(poll_interval=.25)
    except KeyboardInterrupt:pass
    finally:server.server_close()
    return 0

if __name__=='__main__':sys.exit(main())
