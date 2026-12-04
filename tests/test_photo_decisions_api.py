"""The page-facing side of "not this photograph": the HTTP endpoints, the artists list after a rejection, and a restart.

Uses the real server with a fake photograph provider; a library of two small generated files. No service is contacted.
"""
import json

import pytest

from audio_fixtures import write_mp3
from meloshelf.application.webapp import create_server
from meloshelf.domain.artist_identity import ArtistCandidate, decide_link
from meloshelf.infrastructure.artist_identity_store import ArtistLinks
from meloshelf.infrastructure.artist_suggestions import SuggestionDecisions
from meloshelf.infrastructure.secrets import MemorySecretStore
from test_artist_photos import FakeProvider, JPEG
from test_photo_batch import KYGO, LECRAE, build, call, identities, wait


@pytest.fixture
def app(tmp_path):
    music = tmp_path / 'Music'
    for i, credit in enumerate(['Kygo', 'Lecrae']):
        write_mp3(music / f'{i}.mp3', seed=i, tags={'title': f'T{i}', 'artist': credit, 'album': 'A', 'tracknumber': str(i + 1)})
    provider = FakeProvider()
    server, base = build(tmp_path, provider)
    server.jobs.wait(server.jobs.start_scan(str(music))['job_id'], 60)
    for name, mb in (('Kygo', KYGO), ('Lecrae', LECRAE)):
        ArtistLinks(server.database).record(name, decide_link(name, [ArtistCandidate(mb, name, 100)]), looked_up_at=1.0)
    app = {'server': server, 'base': base, 'provider': provider, 'tmp': tmp_path}
    call(app, 'POST', '/api/artist-images/batch')
    wait(app)
    yield app
    server.shutdown()
    server.server_close()


def test_the_artists_list_shows_provenance_and_rights_for_each_photograph(app):
    image = identities(app)['Kygo']['image']
    assert image['provenance'] == 'wikimedia' and image['usage']['embed'] == 'restricted' and image['state'] == 'confirmed'
    assert image['url'].startswith(f'/api/artist-image?mb={KYGO}&v=') and 'file_key' not in json.dumps(image)


def test_rejecting_a_photograph_removes_it_from_the_page_and_the_pass_does_not_bring_it_back(app):
    status, body = call(app, 'POST', '/api/artist-images/reject', {'mb_artist_id': KYGO, 'note': 'not him'})
    assert status == 200 and body['saved'] is True and isinstance(body['event_id'], int)
    assert 'image' not in identities(app)['Kygo'] and 'image' in identities(app)['Lecrae']
    assert call(app, 'GET', f'/api/artist-image?mb={KYGO}')[0] == 404
    call(app, 'POST', '/api/artist-images/batch')
    wait(app)
    assert 'image' not in identities(app)['Kygo']
    assert app['provider'].find_calls.count(KYGO) == 1, 'the rejected artist was not asked about again'


def test_reconsidering_brings_the_photograph_back(app):
    event = call(app, 'POST', '/api/artist-images/reject', {'mb_artist_id': KYGO})[1]['event_id']
    assert call(app, 'POST', '/api/artist-images/reconsider', {'event_id': event})[0] == 200
    call(app, 'POST', '/api/artist-images/fetch', {'mb_artist_id': KYGO})
    assert identities(app)['Kygo']['image']['url'].split('&')[0].endswith(KYGO)
    assert call(app, 'POST', '/api/artist-images/reconsider', {'event_id': event})[0] == 400


def test_the_refusals_are_coded_and_never_echo_the_request(app):
    assert call(app, 'POST', '/api/artist-images/reject', {'mb_artist_id': 'not-an-id'})[0] == 400
    assert call(app, 'POST', '/api/artist-images/reject', {'mb_artist_id': '12345678-0000-4000-8000-000000000001'})[0] == 400
    assert call(app, 'POST', '/api/artist-images/reconsider', {'event_id': 'x'})[0] == 400
    assert call(app, 'POST', '/api/artist-images/reject', {'mb_artist_id': KYGO}, token=False)[0] in (401, 403)


def test_an_identity_the_person_rejected_loses_its_photograph_on_the_page(app):
    SuggestionDecisions(app['server'].database).decide('Kygo', 'reject', mb_artist_id=KYGO, albums=['A'])
    card = identities(app)['Kygo']
    assert 'image' not in card and card.get('mb_artist_id') is None
    assert call(app, 'GET', f'/api/artist-image?mb={KYGO}')[0] == 404
    status, body = call(app, 'POST', '/api/artist-images/fetch', {'mb_artist_id': KYGO})
    assert status == 409 and body['status'] == 'unverified'


def test_a_rejection_survives_a_restart_of_the_application(app):
    call(app, 'POST', '/api/artist-images/reject', {'mb_artist_id': KYGO})
    app['server'].shutdown()
    app['server'].server_close()
    provider = FakeProvider()
    server, base = build(app['tmp'], provider)
    try:
        again = {'server': server, 'base': base, 'provider': provider, 'tmp': app['tmp']}
        call(again, 'POST', '/api/artist-images/batch')
        wait(again)
        assert 'image' not in identities(again)['Kygo'] and 'image' in identities(again)['Lecrae']
        assert KYGO not in provider.find_calls
    finally:
        server.shutdown()
        server.server_close()
