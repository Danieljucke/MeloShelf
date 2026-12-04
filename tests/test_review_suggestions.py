"""Needs Review: a suggestion found by name says where it came from, why it is uncertain and where the recording sits on its
release; a person can reject it for good and reconsider it; an accepted suggestion brings its position, any other correction does not.
Fake catalogue and stored answers: nothing contacts a service."""
import pytest

from meloshelf.application.name_check import NameCheck, suggestion_position
from meloshelf.application.organize_api import _add_catalog_matches, _why
from meloshelf.application.organize_service import OrganizeService
from meloshelf.domain.fallback import METADATA_SUGGESTED
from meloshelf.domain.classify import enriched_tags
from meloshelf.domain.organize import Decision
from meloshelf.infrastructure.database import Database
from meloshelf.infrastructure.fallback_store import FallbackStore
from meloshelf.infrastructure.match_store import MatchStore
from meloshelf.infrastructure.music_api import APIError
from test_release_metadata import FakeMB, release, rec

R1 = '22222222-0000-4000-8000-000000000001'
R2 = '22222222-0000-4000-8000-000000000002'
PATH = 'C:/Songs to check/a.mp3'


@pytest.fixture
def db(tmp_path):
    database = Database(tmp_path / 'lib.sqlite3')
    database.initialize()
    return database


def chosen(ids=(R1,), recording=rec(2)):
    return {'recording_id': recording, 'title': 'Song 2', 'artist': 'The Band', 'duration': 200.0,
            'releases': ['Album One'] * len(ids), 'release_ids': [{'id': i, 'title': 'Album One'} for i in ids]}


def payload():
    return release(R1, 'Album One', [[(1, 'Song 1', []), (2, 'Song 2', [])], [(3, 'Song 3', [])]])


def test_the_position_comes_from_the_one_release_the_recording_is_on(db):
    cache = MatchStore(db)
    mb = FakeMB({R1: payload()})
    place = suggestion_position(mb, cache, chosen())
    assert place == {'release_id': R1, 'release_title': 'Album One', 'date': '2001-05-14', 'disc': 1, 'track': 2, 'track_total': 2,
                     'disc_total': 2}
    suggestion_position(mb, cache, chosen(recording=rec(3)))
    assert mb.calls == [R1], 'the release is asked for once and shared by every song of the album'


def test_several_editions_give_no_position(db):
    assert suggestion_position(FakeMB({R1: payload()}), MatchStore(db), chosen(ids=(R1, R2))) is None


def test_a_recording_the_release_does_not_list_gives_no_position(db):
    assert suggestion_position(FakeMB({R1: payload()}), MatchStore(db), chosen(recording=rec(99))) is None


def test_a_catalogue_failure_leaves_the_suggestion_without_a_position(db):
    check = NameCheck(db, lambda: None)
    answer = (METADATA_SUGGESTED, {'strong': True, 'chosen': chosen(), 'reason': 'ok'})
    broken = FakeMB({}, fail={R1: APIError('down', retryable=True, status=503, kind='provider_error')})
    assert check._with_position(answer, broken) == answer
    assert check._with_position(answer, FakeMB({R1: payload()}))[1]['position']['track'] == 2


def test_a_weak_suggestion_is_not_looked_up_at_all(db):
    check = NameCheck(db, lambda: None)
    mb = FakeMB({R1: payload()})
    answer = (METADATA_SUGGESTED, {'strong': False, 'chosen': chosen()})
    assert check._with_position(answer, mb) == answer and mb.calls == []


def stored(db, **extra):
    FallbackStore(db).put(PATH, METADATA_SUGGESTED, {'strong': True, 'chosen': chosen(), 'reason': 'ok', **extra})


class Check:
    def __init__(self, db):
        self.store = FallbackStore(db)

    def results(self, paths):
        return self.store.get_many(paths)


def test_the_review_item_shows_source_reasons_and_position(db):
    stored(db, position={'release_id': R1, 'release_title': 'Album One', 'date': '2001', 'disc': 1, 'track': 2, 'track_total': 2, 'disc_total': 2})
    items = [{'path': PATH, 'candidates': []}]
    _add_catalog_matches(Check(db), items)
    candidate = items[0]['candidates'][0]
    assert candidate['source'] == 'catalog' and candidate['album'] == 'Album One' and candidate['position']['track'] == 2
    assert candidate['why'] == ['by_name', 'length_agrees']


def test_the_reasons_name_what_is_uncertain():
    assert _why({'strong': False}, ['A', 'B']) == ['by_name', 'length_not_checked', 'several_releases']
    assert _why({'strong': True}, []) == ['by_name', 'length_agrees', 'no_release']


def test_a_rejected_suggestion_is_not_offered_again_and_is_not_looked_up_again(db):
    stored(db)
    assert FallbackStore(db).set_rejected([PATH], True) == 1 and FallbackStore(db).set_rejected([PATH], True) == 0
    items = [{'path': PATH, 'candidates': []}]
    _add_catalog_matches(Check(db), items)
    assert items[0]['candidates'] == [] and items[0]['rejected_suggestion'] is True
    calls = []
    check = NameCheck(db, lambda: calls.append(1) or object())
    assert check.ensure([{'path': PATH, 'name': 'The Band - Song 2.mp3'}]) is False and calls == [], 'an answered song is not asked again'


def test_reconsidering_offers_it_again_and_the_history_of_the_answer_is_kept(db):
    stored(db)
    FallbackStore(db).set_rejected([PATH], True)
    assert FallbackStore(db).set_rejected([PATH], False) == 1
    items = [{'path': PATH, 'candidates': []}]
    _add_catalog_matches(Check(db), items)
    assert items[0]['candidates'][0]['title'] == 'Song 2' and FallbackStore(db).get(PATH)['chosen']['recording_id'] == rec(2)


def test_a_rejection_survives_a_restart(db):
    stored(db)
    FallbackStore(db).set_rejected([PATH], True)
    reopened = FallbackStore(Database(db.path))
    assert reopened.get(PATH)['rejected'] is True


# ── accepting brings the position; another correction does not ───────────────

PLACE = {'release_id': R1, 'release_title': 'Album One', 'date': '2001-05-14', 'disc': 1, 'track': 2, 'track_total': 2, 'disc_total': 2}


def manual(db, title, artist, album):
    with db.write() as c:
        c.execute("INSERT OR REPLACE INTO manual_identities(path,size,mtime_ns,title,artist,album,created_at) VALUES(?,?,?,?,?,?,?)",
                  (PATH, 1, 1, title, artist, album, 1.0))
    with db.read() as c:
        return {r['path']: dict(r) for r in c.execute('SELECT * FROM manual_identities')}


def test_the_suggestion_the_person_accepted_brings_its_position(db):
    stored(db, position=PLACE)
    service = OrganizeService(db, jobs=None)
    got = service._accepted_positions({PATH}, manual(db, 'Song 2', 'The Band', 'Album One'))
    assert got[PATH]['tracknumber'] == '2' and got[PATH]['confirmed_by_person'] is True
    decision = Decision('organize', artist='The Band', album='Album One', title='Song 2', origin='manual')
    assert enriched_tags({}, decision, got[PATH]) == {'+tracknumber': '2/2', '+discnumber': '1/2', '+date': '2001-05-14'}


def test_any_other_correction_brings_nothing_from_the_catalogue(db):
    stored(db, position=PLACE)
    service = OrganizeService(db, jobs=None)
    assert service._accepted_positions({PATH}, manual(db, 'My Title', 'The Band', 'Album One')) == {}
    assert service._accepted_positions({PATH}, manual(db, 'Song 2', 'The Band', 'My Own Album')) == {}
    decision = Decision('organize', artist='The Band', album='Album One', title='Song 2', origin='manual')
    assert enriched_tags({}, decision, {'album': 'Album One', 'tracknumber': '2'}) == {}


def test_a_rejected_suggestion_brings_nothing_even_if_the_identity_matches(db):
    stored(db, position=PLACE)
    FallbackStore(db).set_rejected([PATH], True)
    assert OrganizeService(db, jobs=None)._accepted_positions({PATH}, manual(db, 'Song 2', 'The Band', 'Album One')) == {}


# ── the endpoints ────────────────────────────────────────────────────────────

from test_organize_api import app, begin, call, library  # noqa: E402,F401  (the real server over a generated library)


def test_the_suggestion_endpoints_refuse_nonsense_and_answer_for_unknown_songs(app):
    assert call(app, 'POST', '/api/organize/suggestions/reject', {'paths': []})[0] == 400
    assert call(app, 'POST', '/api/organize/suggestions/reject', {'paths': [1]})[0] == 400
    assert call(app, 'POST', '/api/organize/suggestions/reject', {})[0] == 400
    assert call(app, 'POST', '/api/organize/suggestions/reject', {'paths': ['C:/nowhere.mp3']}) == (200, {'saved': True, 'changed': 0})
    assert call(app, 'POST', '/api/organize/suggestions/reconsider', {'paths': ['C:/nowhere.mp3']})[0] == 200
    assert call(app, 'POST', '/api/organize/suggestions/reject', {'paths': ['x']}, token=False)[0] in (401, 403)


def test_a_rejected_suggestion_is_hidden_through_the_review_route_and_counted(app):
    begin(app)
    _, review = call(app, 'GET', '/api/organize/review')
    waiting = [i['path'] for i in review['items']]
    assert waiting, 'the library has songs waiting in review'
    FallbackStore(app['server'].database).put(waiting[0], METADATA_SUGGESTED,
                                              {'strong': True, 'chosen': chosen(), 'reason': 'ok'})
    _, shown = call(app, 'GET', '/api/organize/review')
    assert any(c['source'] == 'catalog' and c['why'] for i in shown['items'] if i['path'] == waiting[0] for c in i['candidates'])
    assert call(app, 'POST', '/api/organize/suggestions/reject', {'paths': [waiting[0]]})[1]['changed'] == 1
    _, hidden = call(app, 'GET', '/api/organize/review')
    item = next(i for i in hidden['items'] if i['path'] == waiting[0])
    assert not any(c['source'] == 'catalog' for c in item['candidates']) and hidden['rejected_suggestions'] == 1
    call(app, 'POST', '/api/organize/suggestions/reconsider', {'paths': [waiting[0]]})
    _, back = call(app, 'GET', '/api/organize/review')
    assert back['rejected_suggestions'] == 0 and any(c['source'] == 'catalog' for i in back['items'] if i['path'] == waiting[0] for c in i['candidates'])
