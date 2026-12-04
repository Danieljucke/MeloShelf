"""Starting the application contacts nobody and starts no enrichment of the library: every network pass is something the person's
workflow (or a button) starts, bounded and cancellable. Nothing runs at startup, whatever the library holds."""
import threading
import urllib.request

import pytest

from meloshelf.application.webapp import create_server
from meloshelf.domain.models import Track
from meloshelf.infrastructure.repository import LibraryRepository
from meloshelf.infrastructure.secrets import MemorySecretStore


def test_creating_the_server_makes_no_request_and_starts_no_pass(tmp_path, monkeypatch):
    contacted = []
    real = urllib.request.OpenerDirector.open

    def refuse(self, fullurl, *a, **k):
        contacted.append(getattr(fullurl, 'full_url', fullurl))
        raise AssertionError('startup must not contact a service')
    monkeypatch.setattr(urllib.request.OpenerDirector, 'open', refuse)
    html = tmp_path / 'index.html'
    html.write_text('TOKEN: __MELOSHELF_TOKEN__', encoding='utf-8')
    db = tmp_path / 'lib.sqlite3'
    first = create_server(db_path=db, html_path=html, secret_store=MemorySecretStore(),
                          environ={'MELOSHELF_MUSICBRAINZ_USER_AGENT': 'MeloShelf-tests/1 (dev@example.org)'})
    LibraryRepository(first.database).save_many([Track(f'C:/m/{i}.mp3', 1, '.mp3', 1, 'T', f'Artist {i}', 'A', '', 'tagged') for i in range(50)])
    first.server_close()
    before = threading.active_count()
    second = create_server(db_path=db, html_path=html, secret_store=MemorySecretStore(),
                           environ={'MELOSHELF_MUSICBRAINZ_USER_AGENT': 'MeloShelf-tests/1 (dev@example.org)'})
    try:
        assert contacted == []
        assert second.photo_batch.status()['state'] == 'idle' and second.album_enrichment.status()['state'] == 'idle'
        assert second.name_check.status()['running'] is False
        assert threading.active_count() <= before + 1, 'no worker thread was started'
    finally:
        second.server_close()
        monkeypatch.setattr(urllib.request.OpenerDirector, 'open', real)


def test_a_pass_that_was_running_when_the_application_stopped_is_not_restarted(tmp_path):
    html = tmp_path / 'index.html'
    html.write_text('x', encoding='utf-8')
    db = tmp_path / 'lib.sqlite3'
    first = create_server(db_path=db, html_path=html, secret_store=MemorySecretStore(), environ={})
    first.store.set_setting('photo_batch', {'state': 'running', 'done': 3, 'total': 10, 'counts': {}})
    first.server_close()
    second = create_server(db_path=db, html_path=html, secret_store=MemorySecretStore(), environ={})
    try:
        assert second.photo_batch.status()['state'] == 'interrupted', 'it waits for the person; nothing restarts by itself'
    finally:
        second.server_close()
