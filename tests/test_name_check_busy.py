"""MusicBrainz is sometimes busy: one refused search must not stop the others, and the page is told what is happening."""
from audio_fixtures import write_mp3
from meloshelf.application import name_check
from meloshelf.application.name_check import NameCheck
from meloshelf.application.webapp import handler_json
from meloshelf.infrastructure.database import Database
from meloshelf.infrastructure.fallback_store import FallbackStore


def make(tmp_path, monkeypatch, fails, count=8):
    """``fails(title)`` decides whether the catalogue refuses the search for this title."""
    def search(self, title, artist='', *, limit=5):
        self.last_error = 'provider_error' if fails(title) else ''
        return None if fails(title) else []
    monkeypatch.setattr(name_check.FallbackService, 'search', search)
    db = Database(tmp_path / 'lib.sqlite3')
    db.initialize()
    check = NameCheck(db, lambda: object())
    check.pause = 0
    songs = []
    for i in range(count):
        path = tmp_path / f'Band - Song {i}.mp3'
        write_mp3(path, seed=900 + i)
        songs.append({'path': str(path), 'name': path.name})
    return db, check, songs


def answered(db, songs):
    return [i for i, song in enumerate(songs) if FallbackStore(db).get(song['path'])]


def test_one_refused_search_does_not_stop_the_others(tmp_path, monkeypatch):
    db, check, songs = make(tmp_path, monkeypatch, lambda title: title == 'Song 0', count=4)
    check.ensure(songs)
    check.wait()
    assert answered(db, songs) == [1, 2, 3]
    assert check.status() == {'running': False, 'done': 4, 'total': 4}


def test_a_catalogue_that_keeps_refusing_stops_the_check_and_is_left_alone_for_a_while(tmp_path, monkeypatch):
    db, check, songs = make(tmp_path, monkeypatch, lambda title: True)
    check.ensure(songs)
    check.wait()
    assert answered(db, songs) == []
    status = check.status()
    assert status['busy'] is True and status['running'] is False and status['done'] == name_check.MAX_FAILURES
    assert check.ensure(songs) is False                       # no new run while resting
    check.cooldown = 0
    assert check.ensure(songs) is True                        # and it tries again afterwards
    check.wait()


def test_a_page_that_went_away_does_not_raise():
    class Gone:
        def write(self, data):
            raise ConnectionAbortedError()

    class Handler:
        wfile = Gone()
        def send_response(self, status): pass
        def send_header(self, name, value): pass
        def end_headers(self): pass

    handler_json(Handler(), 200, {'ok': True})
