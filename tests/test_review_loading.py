"""Needs Review shows something at once, and does not invent folders or artists out of leftovers."""
from pathlib import Path

import pytest

from meloshelf.application.organize_api import _relative_folder
from meloshelf.domain.fallback import parse_filename
from meloshelf.infrastructure.database import Database
from meloshelf.infrastructure.fallback_store import FallbackStore

PAGE = (Path(__file__).parents[1] / 'src/meloshelf/presentation/web/index.html').read_text(encoding='utf-8')


@pytest.mark.parametrize('loader', ['homeLoading', 'libLoading', 'needLoading'])
def test_every_slow_screen_has_a_loading_card_with_a_retry(loader):
    card = PAGE.split(f'id="{loader}"', 1)[1].split('\n', 1)[0]
    assert 'spinner' in card and 'data-retry' in card


def test_the_songs_are_drawn_without_waiting_for_the_library():
    body = PAGE.split('async function fetchNeeds(){', 1)[1].split('async function loadNeeds', 1)[0]
    assert 'await needLoadArtists' not in body and body.index('needRenderAll()') < body.index('needLoadArtists()')


def test_the_result_button_has_a_label_before_the_count_is_known():
    body = PAGE.split('async function paintResult(status){', 1)[1]
    assert body.index('home.result.checking') < body.index('await refreshReview()')


def test_a_zero_padded_number_before_a_title_is_a_track_number_not_an_artist():
    parsed = parse_filename('07 - Lost My Way.mp3')
    assert (parsed.track_number, parsed.artist, parsed.title) == (7, '', 'Lost My Way')


def test_an_old_review_folder_or_an_outside_folder_is_not_offered_as_a_folder_group(tmp_path):
    root = tmp_path / 'Music'
    assert _relative_folder(str(root), str(tmp_path / 'Other' / 'x.mp3')) == ''
    assert _relative_folder(str(root), str(root / 'À vérifier' / 'x.mp3')) == ''
    assert _relative_folder(str(root), str(root / 'Afro' / 'x.mp3')) == 'Afro'


def test_stored_answers_are_read_together(tmp_path):
    db = Database(tmp_path / 'lib.sqlite3')
    db.initialize()
    store = FallbackStore(db)
    store.put('a.mp3', 'UNIDENTIFIED', {'reason': 'x'})
    found = store.get_many(['a.mp3', 'b.mp3'])
    assert list(found) == ['a.mp3'] and found['a.mp3']['level'] == 'UNIDENTIFIED' and found['a.mp3']['reason'] == 'x'
