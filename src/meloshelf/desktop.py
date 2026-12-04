"""Single-window WebView2 host. The existing authenticated loopback service remains authoritative."""
from __future__ import annotations

import hashlib
import base64
import json
import logging
import os
from pathlib import Path
import sqlite3
import sys
import threading
import time
from urllib.parse import urlsplit

log = logging.getLogger(__name__)
RUNTIME_GUID = '{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}'
RUNTIME_URL = 'https://developer.microsoft.com/microsoft-edge/webview2/'
EXTERNAL_HOSTS = ('github.com', 'learn.microsoft.com', 'developer.microsoft.com', 'musicbrainz.org',
                  'acoustid.org', 'fanart.tv', 'theaudiodb.com', 'wikipedia.org', 'wikimedia.org',
                  'creativecommons.org', 'archive.org', 'lucide.dev')


def application_url(url: str) -> bool:
    try:
        p = urlsplit(url)
        return (p.scheme == 'http' and p.hostname == '127.0.0.1' and bool(p.port) and
                not p.username and not p.password and p.path == '/' and not p.query and not p.fragment)
    except (ValueError, TypeError):
        return False


def legacy_instance_busy(state_file: Path, probe) -> bool:
    try:
        state = json.loads(state_file.read_text(encoding='utf-8'))
        url = state.get('url', '')
        return state.get('desktop') is not True and application_url(url) and bool(probe(url))
    except (OSError, ValueError, TypeError, AttributeError):
        return False


def navigation_allowed(url: str, origin: str | None, bootstrap: str | None = None) -> bool:
    if bootstrap and url == bootstrap:
        return True  # The exact immutable host document, never arbitrary data: content.
    if url == 'about:blank':
        return True  # Only the host supplies this document; no native API is exposed to JavaScript.
    try:
        p, own = urlsplit(url), urlsplit(origin or '')
        return bool(application_url(origin or '') and p.scheme == own.scheme and p.hostname == own.hostname
                    and p.port == own.port and not p.username and not p.password)
    except (ValueError, TypeError):
        return False


def external_allowed(url: str) -> bool:
    try:
        p = urlsplit(url)
        return (p.scheme == 'https' and not p.username and not p.password and p.port in (None, 443) and
                any(p.hostname == h or (p.hostname or '').endswith('.' + h) for h in EXTERNAL_HOSTS))
    except (ValueError, TypeError):
        return False


def clamp_placement(saved: dict, areas: list[tuple[int, int, int, int]]) -> dict:
    """Physical working-area rectangles; detached monitors cannot strand the window off screen."""
    if not areas:
        areas = [(0, 0, 1280, 800)]
    try:
        x, y, w, h = (int(saved[k]) for k in ('x', 'y', 'width', 'height'))
        if w < 320 or h < 400 or max(abs(x), abs(y), w, h) > 100_000:
            raise ValueError
    except (KeyError, TypeError, ValueError, OverflowError):
        a, b, w, h = areas[0]
        w, h = min(1280, w), min(820, h)
        x, y = a + (areas[0][2] - w)//2, b + (areas[0][3] - h)//2
    def overlap(area):
        a, b, aw, ah = area
        return max(0, min(x+w, a+aw)-max(x, a))*max(0, min(y+h, b+ah)-max(y, b))
    area = max(areas, key=overlap)
    a, b, aw, ah = area
    if overlap(area) == 0:
        a, b, aw, ah = areas[0]
        x, y = a+(aw-min(w, aw))//2, b+(ah-min(h, ah))//2
    w, h = min(w, aw), min(h, ah)
    return {'x': max(a, min(x, a+aw-w)), 'y': max(b, min(y, b+ah-h)), 'width': w, 'height': h,
            'maximized': saved.get('maximized') is True}


def runtime_version():
    if sys.platform != 'win32':
        return None
    import winreg
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for prefix in (r'SOFTWARE\Microsoft\EdgeUpdate\Clients', r'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients'):
            try:
                with winreg.OpenKey(hive, prefix + '\\' + RUNTIME_GUID) as key:
                    version = winreg.QueryValueEx(key, 'pv')[0]
                if isinstance(version, str) and version not in ('', '0.0.0.0'):
                    return version
            except OSError:
                pass
    return None


def appearance(database: Path) -> str:
    value = 'system'
    try:
        with sqlite3.connect(f'file:{database.as_posix()}?mode=ro', uri=True, timeout=.1) as db:
            row = db.execute("SELECT value FROM app_settings WHERE key='ui_theme'").fetchone()
            if row:
                value = json.loads(row[0])
    except (OSError, sqlite3.Error, ValueError):
        pass
    if value in ('light', 'dark'):
        return value
    if sys.platform == 'win32':
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Microsoft\Windows\CurrentVersion\Themes\Personalize') as k:
                return 'light' if winreg.QueryValueEx(k, 'AppsUseLightTheme')[0] else 'dark'
        except OSError:
            pass
    return 'light'


def splash_markup(theme: str) -> str:
    logo = (Path(__file__).parent/'presentation'/'web'/'brand'/'MeloShelf-Soundwave.svg').read_text(encoding='utf-8')
    logo = logo[logo.index('<svg'):]
    bg, fg, muted = ('#151115', '#f5eff3', '#bdb1b9') if theme == 'dark' else ('#f6f3f5', '#241b22', '#71616e')
    return f'''<style>
    #ms-desktop-splash{{position:fixed;inset:0;z-index:2147483000;display:grid;place-items:center;
    background:{bg};color:{fg};font-family:"Segoe UI",system-ui,sans-serif;overflow:hidden}}
    #ms-desktop-brand{{display:flex;flex-direction:column;align-items:center;gap:16px}}
    #ms-desktop-brand svg{{width:96px;height:96px;display:block}}
    #ms-desktop-brand span{{font-size:28px;line-height:40px;font-weight:600}}
    #ms-desktop-footer{{position:absolute;bottom:max(32px,env(safe-area-inset-bottom));left:16px;right:16px;
    text-align:center;color:{muted};font-size:16px;line-height:24px}}
    </style><div id="ms-desktop-splash" role="status" aria-label="MeloShelf is starting">
    <div id="ms-desktop-brand">{logo}<span>MeloShelf</span></div>
    <div id="ms-desktop-footer">by Mélo Technology</div></div>'''


def bootstrap_document(theme: str) -> tuple[str, str]:
    html = ('<!doctype html><html><meta charset="utf-8"><body style="margin:0">'+splash_markup(theme)+
            '<script>requestAnimationFrame(()=>requestAnimationFrame(()=>{window.__msSplashPainted=true}))</script></body></html>')
    return html, 'data:text/html;charset=utf-8;base64,' + base64.b64encode(html.encode('utf-8')).decode('ascii')


class Instance:
    """Kernel-owned lifetime, per profile and Windows session; stale JSON is never an instance lock."""
    def __init__(self, folder: Path):
        import ctypes
        self.kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        self.kernel.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
        self.kernel.CreateMutexW.restype = ctypes.c_void_p
        self.kernel.CreateEventW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_wchar_p]
        self.kernel.CreateEventW.restype = ctypes.c_void_p
        self.kernel.OpenEventW.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_wchar_p]
        self.kernel.OpenEventW.restype = ctypes.c_void_p
        self.kernel.CloseHandle.argtypes = [ctypes.c_void_p]
        self.kernel.SetEvent.argtypes = [ctypes.c_void_p]
        self.kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        name = 'Local\\MeloShelf-' + hashlib.sha256(str(folder.resolve()).casefold().encode()).hexdigest()[:32]
        self.handle = self.kernel.CreateMutexW(None, False, name)
        error = ctypes.get_last_error()
        if not self.handle:
            raise OSError(error, 'Cannot establish the application instance')
        self.owner = error != 183
        self.event = None
        self.stop = threading.Event()
        if self.owner:
            self.event = self.kernel.CreateEventW(None, False, False, name+'-focus')
            if not self.event:
                self.close()
                raise OSError('Cannot create the application focus event')
        else:
            try:
                pid = int(json.loads((folder/'instance.json').read_text(encoding='utf-8'))['pid'])
                ctypes.windll.user32.AllowSetForegroundWindow(pid)
            except (OSError, ValueError, KeyError, TypeError):
                pass
            for _ in range(40):
                event = self.kernel.OpenEventW(2, False, name+'-focus')
                if event:
                    self.kernel.SetEvent(event)
                    self.kernel.CloseHandle(event)
                    break
                time.sleep(.05)

    def listen(self, focus):
        def worker():
            while not self.stop.is_set():
                if self.kernel.WaitForSingleObject(self.event, 200) == 0:
                    focus()
        self.thread = threading.Thread(target=worker, name='desktop-focus', daemon=True)
        self.thread.start()

    def close(self):
        self.stop.set()
        if getattr(self, 'thread', None):
            self.thread.join(1)
        for handle in (self.event, self.handle):
            if handle:
                self.kernel.CloseHandle(handle)
        self.event = self.handle = None


class Desktop:
    def __init__(self, database: Path, folder: Path, *, port=0, server_factory=None):
        self.database, self.folder, self.port = database, folder, port
        self.server_factory = server_factory
        self.server = self.window = self.panel = None
        self.origin = None
        self.closed = threading.Event()
        self.boot_thread = None
        self.ready = False
        self.failed = False
        self.attempt = 0
        self.closing = False
        self.http_workers = 0
        self.host_ready = False
        self.ui_ready = threading.Event()
        self.start_pending = False
        self.owns_state = False
        self.lock = threading.Lock()
        self.theme = appearance(database)

    def post_started(self):
        with self.lock:
            if self.closing or self.closed.is_set():
                return False
            self.http_workers += 1
            return True

    def post_finished(self):
        with self.lock:
            self.http_workers -= 1

    def begin(self):
        if not self.host_ready or self.closed.is_set() or self.closing or (self.boot_thread and self.boot_thread.is_alive()):
            return
        self.ready = False
        self.failed = False
        self.attempt += 1
        attempt = self.attempt
        def boot():
            try:
                if self.closed.is_set() or self.closing:
                    return
                if self.server is None:
                    from meloshelf.launcher import _answers
                    if legacy_instance_busy(self.folder/'instance.json', _answers):
                        self.recovery('An earlier MeloShelf version is still running. Close its control window, then choose Retry. No second library service has been started.')
                        return
                    from meloshelf.application.webapp import create_server
                    self.server = (self.server_factory or create_server)(db_path=self.database, port=self.port)
                    self.server.desktop_host = self
                    self.server.folder_picker = lambda kind: self.pick_dialog(kind)
                    self.server.file_picker = lambda kind: self.pick_dialog(kind)
                    self.server.desktop_splash = splash_markup(self.theme)
                    self.origin = f'http://127.0.0.1:{self.server.server_address[1]}/'
                    self.serve_thread = threading.Thread(target=self.server.serve_forever, kwargs={'poll_interval':.1},
                                                        daemon=True, name='desktop-http')
                    self.serve_thread.start()
                    (self.folder/'instance.json').write_text(json.dumps({'pid':os.getpid(), 'url':self.origin, 'desktop':True}), encoding='utf-8')
                    self.owns_state = True
                if not self.closed.is_set() and not self.closing:
                    self.window.load_url(self.origin)
            except Exception:
                log.exception('Desktop backend initialization failed')
                if self.server and not getattr(self, 'serve_thread', None):
                    self.server.server_close()
                    self.server = None
                self.recovery('MeloShelf could not open the library. Your music has not been changed. Retry, or open the diagnostic log.')
        self.boot_thread = threading.Thread(target=boot, name='desktop-startup', daemon=True)
        self.boot_thread.start()
        def watchdog():
            if not self.closed.wait(60) and attempt == self.attempt and not self.ready and not self.closing:
                self.recovery('Startup is taking longer than expected. Check the diagnostic log, then retry. Your files remain safe.')
        threading.Thread(target=watchdog, name='desktop-startup-timeout', daemon=True).start()

    def loaded(self):
        def check():
            try:
                url = self.window.get_current_url()
                if not url or url == 'about:blank' or url == getattr(self, 'bootstrap_url', None):
                    for _ in range(30):
                        if self.closed.wait(.02) or self.closing:
                            return
                        painted = self.window.evaluate_js("window.__msSplashPainted===true && !!document.getElementById('ms-desktop-brand')")
                        if painted:
                            if self.panel and not self.failed:
                                self.panel.hide()
                            break
                    return
                if not navigation_allowed(url, self.origin):
                    return
                for _ in range(300):
                    if self.closed.wait(.1) or self.closing:
                        return
                    state = self.window.evaluate_js('({ready:window.__meloshelfUsable===true,failed:window.__meloshelfStartupError===true})')
                    if state and state.get('ready'):
                        self.ready = True
                        self.panel.show_main()
                        log.info('Native interface is ready')
                        return
                    if state and state.get('failed'):
                        break
                self.recovery('The interface could not finish loading. Retry, or open the diagnostic log.')
            except Exception:
                if not self.closed.is_set():
                    log.exception('Native interface readiness check failed')
        threading.Thread(target=check, name='desktop-render-ready', daemon=True).start()

    def recovery(self, message):
        self.failed = True
        if self.panel and not self.closed.is_set() and not self.closing:
            self.panel.recovery(message)

    def active(self):
        if self.start_pending or self.http_workers or (self.boot_thread and self.boot_thread.is_alive()):
            return True
        if not self.server:
            return False
        s = self.server
        threads = list(s.jobs._threads.values())
        threads += [getattr(getattr(s, name, None), '_thread', None) for name in
                    ('organizer', 'photo_batch', 'album_enrichment', 'fallback_jobs')]
        threads += [getattr(s, 'enrichment_thread', None)]
        return (any(t and t.is_alive() for t in threads) or s.health.status()['state'] in ('running', 'paused'))

    def close_requested(self):
        if self.closing:
            return False
        with self.lock:
            if not self.active():
                self.closing = True
                return None
        if not self.window.create_confirmation_dialog('Close MeloShelf?',
                'Work will pause after the current file is verified. MeloShelf will wait for backup and restore operations to finish. Close when it is safe?'):
            return False
        self.closing = True
        if self.panel:
            self.panel.waiting('Finishing the current work safely…')
        def settle():
            if self.server:
                s = self.server
                s.organizer.pause()
                s.jobs.pause_all()
                s.health.control('cancel')
                s.photo_batch.cancel()
                s.album_enrichment.cancel()
                s.fallback_jobs.cancel()
                if getattr(s, 'enrichment_thread', None) and s.enrichment_thread.is_alive():
                    from meloshelf.application.artist_enrichment import EnrichmentService
                    with s.database.read() as db:
                        ids = [r[0] for r in db.execute("SELECT id FROM artist_enrichment_jobs WHERE status IN ('queued','running')")]
                    service = EnrichmentService(s.database, None)
                    for job_id in ids:
                        from meloshelf.application.artist_enrichment import JobError
                        try:
                            service.pause(job_id)
                        except JobError:
                            pass  # The worker may have completed between the query and the pause.
            while self.active():
                time.sleep(.1)
            self.window.events.closing -= self.close_requested
            self.window.destroy()
        threading.Thread(target=settle, name='desktop-safe-close', daemon=True).start()
        return False

    def shutdown(self):
        self.closed.set()
        if self.server:
            thread = getattr(self, 'serve_thread', None)
            if thread and thread.is_alive():
                self.server.shutdown()
                thread.join(5)
            self.server.server_close()
        if self.owns_state:
            (self.folder/'instance.json').unlink(missing_ok=True)


def run_desktop(database: Path, folder: Path, *, port=0, debug_port=None):
    from meloshelf.desktop_windows import run_window, runtime_recovery
    folder.mkdir(parents=True, exist_ok=True)
    instance = Instance(folder)
    if not instance.owner:
        instance.close()
        return 0
    host = Desktop(database, folder, port=port)
    try:
        if not runtime_version() and not runtime_recovery(folder, host.theme):
            return 5
        return run_window(host, instance, debug_port=debug_port)
    except Exception:
        log.exception('Desktop host could not start')
        runtime_recovery(folder, host.theme)
        return 5
    finally:
        host.shutdown()
        instance.close()
