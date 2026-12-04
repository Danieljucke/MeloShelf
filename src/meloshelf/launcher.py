"""Windowed executable entry point: native WebView2, or an explicit isolated headless service."""
import argparse
import json
import logging
import logging.handlers
import os
import sys
import threading
import urllib.request
from pathlib import Path


def data_dir(environ=None) -> Path:
    """Where the launcher keeps its log and instance file: outside the installation folder, per user."""
    env = os.environ if environ is None else environ
    base = env.get('LOCALAPPDATA') or str(Path.home() / 'AppData' / 'Local')
    return Path(base) / 'MeloShelf'


def running_instance(state_file: Path, probe=None):
    """The URL of an instance that is already serving, or ''. ``probe(url)`` says whether the address answers."""
    try:
        url = json.loads(Path(state_file).read_text(encoding='utf-8')).get('url', '')
    except (OSError, ValueError, AttributeError):
        return ''
    from meloshelf.desktop import application_url
    if not isinstance(url, str) or not application_url(url):
        return ''
    probe = probe or _answers
    return url if probe(url) else ''


def _answers(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=1.5) as response:
            return response.status == 200 and b'MeloShelf' in response.read(65536)
    except (OSError, ValueError):
        return False


def _prepare_streams(folder: Path):
    """A windowed program has no stdout/stderr; give the application's prints and logging a rotating file."""
    folder.mkdir(parents=True, exist_ok=True)
    from meloshelf.infrastructure import log_redaction
    log_redaction.install()
    handler = logging.handlers.RotatingFileHandler(folder / 'meloshelf.log', maxBytes=1_000_000, backupCount=3, encoding='utf-8')
    handler.setFormatter(logging.Formatter('time=%(asctime)s level=%(levelname)s logger=%(name)s %(message)s'))
    logging.getLogger().addHandler(handler)
    logging.getLogger().setLevel(logging.INFO)
    if sys.stdout is None or sys.stderr is None:
        stream = open(folder / 'meloshelf-console.log', 'a', encoding='utf-8', buffering=1)
        sys.stdout = sys.stdout or stream
        sys.stderr = sys.stderr or stream


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if sys.platform == 'win32':
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('MeloTechnology.MeloShelf')
        try:
            ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        except AttributeError:
            pass
    if argv[:1] == ['--pick-folder']:
        from meloshelf.application.organize_api import choose_folder_dialog
        print(choose_folder_dialog(argv[1] if len(argv) > 1 else 'Choose a folder'), end='')
        return 0
    if argv[:1] == ['--pick-file']:
        from meloshelf.application.organize_api import choose_file_dialog
        print(choose_file_dialog(argv[1] if len(argv) > 1 else 'open'), end='')
        return 0
    if '--no-browser' in argv:
        # Explicit command-line runs use the supplied database and never reuse the desktop instance.
        from meloshelf.__main__ import main as serve
        return serve(argv)
    parser = argparse.ArgumentParser(description='MeloShelf native desktop')
    parser.add_argument('--db', type=Path)
    parser.add_argument('--port', type=int, default=0)
    parser.add_argument('--debug-webview-port', type=int)
    args = parser.parse_args(argv)
    if not 0 <= args.port <= 65535 or (args.debug_webview_port is not None and not 1024 <= args.debug_webview_port <= 65535):
        parser.error('Invalid local port')
    default_database = (Path.home()/'.meloshelf'/'library.sqlite3').resolve()
    database = args.db.resolve() if args.db else default_database
    folder = data_dir() if database == default_database else database.parent/'.desktop'
    _prepare_streams(folder)
    from meloshelf.desktop import run_desktop
    return run_desktop(database, folder, port=args.port, debug_port=args.debug_webview_port)


if __name__ == '__main__':
    sys.exit(main())
