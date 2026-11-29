"""Songs waiting in review are looked up by the title and artist in their name. A fake catalogue: nothing goes online."""
from audio_fixtures import write_mp3
from meloshelf.application.name_check import NameCheck, check_one
from meloshelf.infrastructure.database import Database
from meloshelf.infrastructure.fallback_store import FallbackStore

NOTHING = {'order': {}, 'noise': {}, 'spelling': {}}


def song(title, artist, duration=200.0, rid='r1', releases=('Love, Damini',)):
    return {'recording_id': rid, 'title': title, 'artist': artist, 'duration': duration, 'releases': list(releases),
            'search_score': 100}


class Catalogue:
    """Answers a search only for the exact (title, artist) it knows."""
    def __init__(self, known=None, fail=False):
        self.known = known or {}
        self.fail = fail
        self.asked = []
        self.last_error = ''

    def search(self, title, artist='', *, limit=5):
        self.asked.append((title, artist))
        if self.fail:
            self.last_error = 'provider_error'
            return None
        return self.known.get((title, artist), [])


def length(seconds):
    return lambda path: seconds


def test_an_artist_title_name_found_with_a_matching_length_is_a_strong_suggestion():
    catalogue = Catalogue({('Last Last', 'Burna Boy'): [song('Last Last', 'Burna Boy')]})
    level, data = check_one('x.mp3', 'Burna Boy - Last Last.mp3', catalogue, NOTHING, length(201))
    assert level == 'METADATA_SUGGESTED' and data['order'] == 'artist_title' and data['strong'] is True
    assert data['chosen']['title'] == 'Last Last' and data['acoustically_verified'] is False
    assert catalogue.asked == [('Last Last', 'Burna Boy')]          # a strong first reading saves the second request


def test_a_title_artist_name_is_found_through_the_swapped_reading():
    catalogue = Catalogue({('Last Last', 'Burna Boy'): [song('Last Last', 'Burna Boy')]})
    level, data = check_one('x.mp3', 'Last Last - Burna Boy.mp3', catalogue, NOTHING, length(200))
    assert level == 'METADATA_SUGGESTED' and data['order'] == 'title_artist'


def test_a_name_both_readings_match_is_not_suggested():
    catalogue = Catalogue({('B', 'A'): [song('B', 'A', rid='r1')], ('A', 'B'): [song('A', 'B', rid='r2')]})
    level, data = check_one('x.mp3', 'A - B.mp3', catalogue, NOTHING, length(205))   # 5 s off: neither is strong
    assert level == 'UNIDENTIFIED' and 'both' in data['reason']


def test_a_length_a_few_seconds_off_is_a_suggestion_but_not_a_strong_one():
    catalogue = Catalogue({('Last Last', 'Burna Boy'): [song('Last Last', 'Burna Boy', duration=200.0)]})
    level, data = check_one('x.mp3', 'Burna Boy - Last Last.mp3', catalogue, NOTHING, length(206))
    assert level == 'METADATA_SUGGESTED' and data['strong'] is False


def test_learned_noise_and_spelling_are_used_in_the_search():
    learned = {'order': {}, 'noise': {'mp3juice': 'MP3Juice'}, 'spelling': {'beyonce': 'Beyoncé'}}
    catalogue = Catalogue({('Halo', 'Beyoncé'): [song('Halo', 'Beyoncé')]})
    level, data = check_one('x.mp3', 'Beyonce - Halo [MP3Juice].mp3', catalogue, learned, length(200))
    assert level == 'METADATA_SUGGESTED' and catalogue.asked[0] == ('Halo', 'Beyoncé')


def test_a_provider_failure_is_not_an_answer():
    assert check_one('x.mp3', 'Burna Boy - Last Last.mp3', Catalogue(fail=True), NOTHING, length(200)) is None


# ── the background check ──

class Client:
    pass


def make(tmp_path, *, enabled=True, client=True):
    db = Database(tmp_path / 'lib.sqlite3')
    db.initialize()
    check = NameCheck(db, lambda: Client() if client else None, enabled=lambda: enabled)
    return db, check


def songs(tmp_path, *names):
    out = []
    for i, name in enumerate(names):
        path = tmp_path / name
        write_mp3(path, seed=500 + i)
        out.append({'path': str(path), 'name': name})
    return out


def test_the_check_stores_an_answer_for_each_song_and_never_asks_twice(tmp_path, monkeypatch):
    from meloshelf.application import name_check
    asked = []

    def search(self, title, artist='', *, limit=5):
        asked.append((title, artist))
        return [song('Last Last', 'Burna Boy', duration=None)] if (title, artist) == ('Last Last', 'Burna Boy') else []
    monkeypatch.setattr(name_check.FallbackService, 'search', search)
    db, check = make(tmp_path)
    waiting = songs(tmp_path, 'Burna Boy - Last Last.mp3', 'Untitled.mp3')
    assert check.ensure(waiting) is True
    check.wait()
    stored = FallbackStore(db).get(waiting[0]['path'])
    assert stored['level'] in ('METADATA_SUGGESTED', 'UNIDENTIFIED')
    assert FallbackStore(db).get(waiting[1]['path']) is None        # no artist in the name: nothing to look up
    count = len(asked)
    assert check.ensure(waiting) is False and len(asked) == count
    assert check.status() == {'running': False, 'done': 1, 'total': 1}


def organized(tmp_path, names, *, offline=False):
    """A real organize run of untagged songs (all wait in review) and the server the review route reads."""
    from types import SimpleNamespace
    from meloshelf.application.jobs import JobService
    from meloshelf.application.organize_service import OrganizeService
    from meloshelf.infrastructure.match_store import MatchStore
    from test_organize_service import ScriptedRecognition
    source, dest = tmp_path / 'Music', tmp_path / 'Organized'
    for i, name in enumerate(names):
        write_mp3(source / name, seed=600 + i)
    db = Database(tmp_path / 'lib.sqlite3')
    db.initialize()
    recognition = ScriptedRecognition(MatchStore(db), {})
    jobs = JobService(db, recognition_factory=lambda offline, should_cancel: recognition)
    service = OrganizeService(db, jobs, tagger=None, free_space=lambda path: 10**12)
    service.run(str(source), str(dest), offline=offline)
    check = NameCheck(db, lambda: Client())
    return SimpleNamespace(organizer=service, store=MatchStore(db), name_check=check)


def test_strong_matches_found_by_name_come_first_and_form_one_group(tmp_path, monkeypatch):
    from meloshelf.application import name_check, organize_api

    def search(self, title, artist='', *, limit=5):
        return [song('Last Last', 'Burna Boy', duration=200.0)] if (title, artist) == ('Last Last', 'Burna Boy') else []
    monkeypatch.setattr(name_check.FallbackService, 'search', search)
    monkeypatch.setattr(name_check, 'read_duration', lambda path: 201.0)
    server = organized(tmp_path, ['Last Last - Burna Boy.mp3', 'Nobody - Knows.mp3'])
    first = organize_api.get(server, '/api/organize/review', {})[1]
    assert first['name_check']['total'] == 2 and first['counts']['waiting'] == 2
    server.name_check.wait()
    body = organize_api.get(server, '/api/organize/review', {})[1]
    items = {i['name']: i for i in body['items']}
    found = items['Last Last - Burna Boy.mp3']['candidates'][0]
    assert (found['source'], found['title'], found['artist'], found['strong']) == ('catalog', 'Last Last', 'Burna Boy', True)
    assert found['album'] == 'Love, Damini'
    assert items['Nobody - Knows.mp3']['candidates'][0]['source'] == 'filename'
    assert body['groups'][0]['kind'] == 'catalog' and body['groups'][0]['size'] == 1
    assert body['name_check'] == {'running': False, 'done': 2, 'total': 2}


def test_after_an_offline_run_nothing_is_looked_up(tmp_path, monkeypatch):
    from meloshelf.application import name_check, organize_api
    asked = []
    monkeypatch.setattr(name_check.FallbackService, 'search', lambda self, *a, **k: asked.append(a) or [])
    server = organized(tmp_path, ['Last Last - Burna Boy.mp3'], offline=True)
    body = organize_api.get(server, '/api/organize/review', {})[1]
    server.name_check.wait()
    assert body['name_check']['running'] is False and asked == []


def test_nothing_is_sent_when_switched_off_offline_or_without_a_client(tmp_path):
    waiting = songs(tmp_path, 'Burna Boy - Last Last.mp3')
    assert make(tmp_path / 'a', enabled=False)[1].ensure(waiting) is False
    assert make(tmp_path / 'b')[1].ensure(waiting, offline=True) is False
    assert make(tmp_path / 'c', client=False)[1].ensure(waiting) is False
