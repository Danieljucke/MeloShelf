"""Bulk review saves and dismissals accept their real sizes over HTTP; every other route keeps the small limit.

Requests go through the real handler, so the body limit, the status and the error code are what the page receives.
"""
import json
import threading
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from meloshelf.application.webapp import create_server


@pytest.fixture
def app(tmp_path):
    html = tmp_path / 'index.html'
    html.write_text('TOKEN: __MELOSHELF_TOKEN__', encoding='utf-8')
    server = create_server(db_path=tmp_path / 's.sqlite3', html_path=html)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server, f'http://127.0.0.1:{server.server_address[1]}'
    server.shutdown()
    server.server_close()
    thread.join(timeout=2)


def long_windows_path(i):
    """About 200 characters, like a real deep path under the review folder."""
    parts = ['C:', 'Users', 'Listener', 'Music', 'Songs to check',
             'Collection of field recordings from the 2024 trip', f'Subfolder with a fairly long name {i:04d}',
             f'WhatsApp Audio 2024-01-01 at 10.00.{i % 60:02d} {i:05d}.mp3']
    return chr(92).join(parts)


def send(server, base, path, data=None, raw=None):
    body = raw if raw is not None else json.dumps(data).encode('utf-8')
    request = Request(base + path, data=body, method='POST', headers={
        'Content-Type': 'application/json', 'X-MeloShelf-Token': server.token})
    try:
        with urlopen(request, timeout=10) as response:
            return response.status, json.load(response)
    except HTTPError as exc:
        return exc.code, json.loads(exc.read().decode('utf-8') or '{}')


def items(count):
    return [{'path': long_windows_path(i), 'title': f'Song {i}', 'artist': 'Artist', 'album': '', 'overwrite': False}
            for i in range(count)]


def test_a_chunk_of_500_long_windows_paths_is_accepted(app):
    server, base = app
    status, answer = send(server, base, '/api/organize/resolve-many', {'items': items(500), 'dry_run': True})
    assert status == 200 and 'code' not in answer, (status, answer)


def test_dismissing_5000_long_windows_paths_passes_the_size_check(app):
    server, base = app
    paths = [long_windows_path(i) for i in range(5000)]
    status, answer = send(server, base, '/api/organize/review/dismiss', {'paths': paths})
    # No review folder exists in this fresh server, so the request stops after the size check, with its own code.
    assert status == 409 and answer['code'] == 'nothing_organized_yet', (status, answer)


def test_a_3_mb_body_to_resolve_many_is_refused_as_too_large(app):
    server, base = app
    raw = json.dumps({'items': [{'path': 'x' * 3000}] * 1000}).encode('utf-8')
    assert len(raw) > 2_000_000
    status, answer = send(server, base, '/api/organize/resolve-many', raw=raw)
    assert status in (400, 413)
    assert answer['code'] == 'payload_too_large'


def test_a_40_kb_body_to_a_small_route_is_refused_as_too_large(app):
    server, base = app
    status, answer = send(server, base, '/api/ui-preferences', {'note': 'x' * 40_000})
    assert status in (400, 413)
    assert answer['code'] == 'payload_too_large'


def test_bad_json_is_still_invalid_json(app):
    server, base = app
    status, answer = send(server, base, '/api/organize/resolve-many', raw=b'{not json')
    assert status == 400 and answer['code'] == 'invalid_json'
