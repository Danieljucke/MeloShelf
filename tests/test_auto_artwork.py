"""Opening a populated library queues artwork without blocking the HTTP request."""
import threading

from meloshelf.application.webapp import create_server
from meloshelf.infrastructure.secrets import MemorySecretStore


def test_open_library_starts_each_background_pass_once(tmp_path):
    html = tmp_path / 'index.html'
    html.write_text('__MELOSHELF_TOKEN__', encoding='utf-8')
    server = create_server(db_path=tmp_path / 'library.sqlite3', html_path=html,
                           secret_store=MemorySecretStore(), environ={})
    calls, complete = [], threading.Event()
    try:
        server.config.musicbrainz_user_agent = lambda: ('test-agent', 'setting')
        server.repo.count_tracks = lambda: 1
        server.photo_batch.start = lambda: calls.append('photos')
        server.album_enrichment.start = lambda: (calls.append('albums'), complete.set())
        server.start_missing_artwork()
        server.start_missing_artwork()
        assert complete.wait(2)
        assert calls == ['photos', 'albums']
    finally:
        server.server_close()


def test_open_library_retries_after_contact_is_configured(tmp_path):
    html = tmp_path / 'index.html'
    html.write_text('__MELOSHELF_TOKEN__', encoding='utf-8')
    server = create_server(db_path=tmp_path / 'library.sqlite3', html_path=html,
                           secret_store=MemorySecretStore(), environ={})
    contact = ['']
    complete = threading.Event()
    try:
        server.config.musicbrainz_user_agent = lambda: (contact[0], 'setting')
        server.repo.count_tracks = lambda: 1
        server.photo_batch.start = lambda: complete.set()
        server.album_enrichment.start = lambda: None
        server.start_missing_artwork()
        import time
        deadline = time.time() + 2
        while server._artwork_auto_started and time.time() < deadline:time.sleep(.01)
        assert not complete.is_set()
        contact[0] = 'test-agent'
        server.start_missing_artwork()
        assert complete.wait(2)
    finally:
        server.server_close()
