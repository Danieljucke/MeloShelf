"""The organizer through the real HTTP layer: validation, token protection, a full run, review and resolve."""
import json
import threading
import time

import pytest

from meloshelf.application.webapp import create_server
from meloshelf.infrastructure.secrets import MemorySecretStore
from test_organize_service import SCRIPT, ScriptedRecognition, library, listing  # noqa: F401  (fixtures and helpers)
from test_qa_api import request


@pytest.fixture
def app(tmp_path, library):
    html = tmp_path / 'index.html'
    html.write_text('TOKEN: __MELOSHELF_TOKEN__', encoding='utf-8')
    opened, holder = [], {}

    def factory(offline, should_cancel):
        return holder['recognition']

    running = create_server(db_path=tmp_path / 'lib.sqlite3', html_path=html, secret_store=MemorySecretStore(), environ={},
                            recognition_factory=factory, preflight=lambda offline: '',
                            explorer_opener=opened.append, folder_picker=lambda kind: str(tmp_path / 'picked'))
    from meloshelf.infrastructure.match_store import MatchStore
    holder['recognition'] = ScriptedRecognition(MatchStore(running.database), SCRIPT)
    thread = threading.Thread(target=running.serve_forever, kwargs={'poll_interval': .01}, daemon=True)
    thread.start()
    yield {'server': running, 'base': f'http://127.0.0.1:{running.server_address[1]}', 'opened': opened,
           'source': library, 'dest': tmp_path / 'Organized'}
    running.shutdown()
    running.server_close()


def call(app, method, path, body=None, *, token=True):
    status, _, raw = request(app['base'], method, path, body, token=app['server'].token if token else None)
    return status, json.loads(raw.decode('utf-8'))


def finish(app, timeout=60):
    deadline = time.time() + timeout
    while time.time() < deadline:
        _, status = call(app, 'GET', '/api/organize/status')
        if status['phase'] in ('completed', 'completed_with_errors', 'failed', 'paused', 'cancelled'):
            return status
        time.sleep(0.1)
    raise AssertionError('the workflow did not finish')


def begin(app):
    status, body = call(app, 'POST', '/api/organize/start', {'source': str(app['source']), 'dest': str(app['dest'])})
    assert status == 202 and body['started'] is True, body
    return finish(app)


def test_a_destination_inside_the_source_is_refused_with_a_stable_code(app):
    status, body = call(app, 'POST', '/api/organize/preview',
                        {'source': str(app['source']), 'dest': str(app['source'] / 'Organized')})
    assert status == 400 and body['code'] == 'destination_inside_source'
    status, body = call(app, 'POST', '/api/organize/start', {'source': str(app['source']), 'dest': str(app['source'])})
    assert status == 400 and body['code'] == 'destination_is_source'
    assert not (app['source'] / 'Organized').exists()


def test_starting_needs_the_session_token(app):
    status, body = call(app, 'POST', '/api/organize/start', {'source': str(app['source']), 'dest': str(app['dest'])}, token=False)
    assert status == 403 and body['code'] == 'token_invalid'
    assert not app['dest'].exists()


def test_a_missing_source_folder_is_a_clear_error(app, tmp_path):
    status, body = call(app, 'POST', '/api/organize/start', {'source': str(tmp_path / 'nowhere'), 'dest': str(app['dest'])})
    assert status == 400 and body['code'] == 'folder_not_found'


def test_a_full_run_organizes_the_files_and_reports_honest_results(app):
    status = begin(app)
    assert status['phase'] == 'completed'
    assert status['summary']['total'] == 9 and status['summary']['review'] == 2 and status['summary']['organized'] == 7
    files = listing(app['dest'])
    assert 'Lecrae/Anomaly/01 - Give In.mp3' in files and 'À vérifier/0043.mp3' in files


def test_the_organized_library_lists_what_was_copied_by_artist_and_album(app):
    begin(app)
    status, library_view = call(app, 'GET', '/api/organize/library')
    assert status == 200 and library_view['dest'] == str(app['dest'])
    artists = {a['name']: a for a in library_view['artists']}
    assert set(artists) == {'Duo', 'Lecrae', 'Queen'}
    assert [t['file'] for t in {a['name']: a for a in artists['Lecrae']['albums']}['Anomaly']['tracks']] == [
        '01 - Give In.mp3', '02 - Fear.mp3', '03 - Broken.mp3']
    assert library_view['review_count'] == 2


def test_the_review_list_explains_each_unresolved_file_and_what_the_evidence_suggests(app):
    begin(app)
    status, review = call(app, 'GET', '/api/organize/review')
    items = {i['name']: i for i in review['items']}
    assert set(items) == {'0043.mp3', '0044.mp3'}
    assert items['0043.mp3']['reason_code'] == 'not_recognised'
    assert items['0044.mp3']['reason_code'] == 'version_unclear'
    assert items['0044.mp3']['candidates'][0]['title'] == 'Maybe Live'
    assert items['0043.mp3']['audio_url'].startswith('/api/audio?path=')


def test_resolving_a_file_then_organizing_again_moves_it_into_the_library(app):
    begin(app)
    path = str(app['source'] / 'Downloads' / '0043.mp3')
    status, body = call(app, 'POST', '/api/organize/resolve', {'path': path, 'title': 'Known Now', 'artist': 'Someone', 'album': 'Disc'})
    assert status == 200
    status = begin(app)
    files = listing(app['dest'])
    assert 'Someone/Disc/Known Now.mp3' in files and 'À vérifier/0043.mp3' not in files
    assert status['summary']['review'] == 1


def test_a_resolution_without_a_title_or_artist_is_refused(app):
    path = str(app['source'] / 'Downloads' / '0043.mp3')
    status, body = call(app, 'POST', '/api/organize/resolve', {'path': path, 'title': '', 'artist': 'x'})
    assert status == 400 and body['code'] == 'identity_required'


def test_open_folder_opens_only_the_configured_destination(app):
    status, body = call(app, 'POST', '/api/organize/open', {})
    assert status == 409 and body['code'] == 'nothing_organized_yet' and app['opened'] == []
    begin(app)
    status, body = call(app, 'POST', '/api/organize/open', {'path': 'C:/Windows'})
    assert status == 200 and app['opened'] == [str(app['dest'])], 'the request cannot choose another folder'


def test_the_folder_picker_returns_the_chosen_folder(app, tmp_path):
    status, body = call(app, 'POST', '/api/organize/pick', {'kind': 'dest'})
    assert status == 200 and body['path'] == str(tmp_path / 'picked')


def test_the_status_explains_a_recogniser_that_could_not_run(app):
    app['server'].jobs.preflight = lambda offline: 'fpcalc_unavailable'
    status = begin(app)
    assert status['recognition_blocker'] == 'fpcalc_unavailable'
    assert status['blocker']['code'] == 'fpcalc_unavailable' and status['blocker']['label'] and status['blocker']['hint']
    assert status['summary']['review'] == 3, 'what could not be identified waits for review'
