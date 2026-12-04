"""What a verified MusicBrainz release may add to an organized copy, and what it never may.

Only CURRENT facts of a verified release (level 3 or stronger) become tags, and only into fields the file does not already fill:
nothing a person typed, nothing the file already says, nothing from an uncertain edition, a version mismatch or a conflict.
Written values go through the tag writer's fill-only mode, so even a stale database cannot make it replace a real tag.
"""
import pytest
from mutagen.id3 import ID3
from mutagen.easyid3 import EasyID3

from audio_fixtures import write_mp3
from meloshelf.domain.classify import enriched_tags
from meloshelf.domain.organize import Decision
from meloshelf.infrastructure.tag_writer import write_tags

FACTS = {'album': 'Album One', 'albumartist': 'The Band', 'tracknumber': '3', 'tracktotal': '12', 'discnumber': '2', 'disctotal': '2',
         'date': '2001-05-14', 'isrc': 'USRC17607839'}


def decision(album='Album One', status='organize', origin='recognition'):
    return Decision(status, artist='The Band', album=album, title='Song', origin=origin)


def test_a_verified_release_fills_the_fields_the_file_lacks():
    tags = enriched_tags({'title': 'Song', 'artist': 'The Band', 'album': 'Album One'}, decision(), FACTS)
    assert tags == {'+tracknumber': '3/12', '+discnumber': '2/2', '+date': '2001-05-14', '+albumartist': 'The Band', '+isrc': 'USRC17607839'}


def test_a_single_disc_release_writes_no_disc_total():
    tags = enriched_tags({}, decision(), {**FACTS, 'discnumber': '1', 'disctotal': '1'})
    assert tags['+discnumber'] == '1'


def test_fields_the_file_already_has_are_not_offered():
    have = {'tracknumber': '7', 'discnumber': '1', 'year': '1999'}
    tags = enriched_tags(have, decision(), FACTS)
    assert set(tags) == {'+albumartist', '+isrc'}


def test_a_release_that_is_not_the_album_the_file_is_filed_under_adds_nothing():
    assert enriched_tags({}, decision(album='My Own Album'), FACTS) == {}


def test_a_review_decision_or_missing_facts_add_nothing():
    assert enriched_tags({}, decision(status='review'), FACTS) == {}
    assert enriched_tags({}, decision(), {}) == {}
    assert enriched_tags({}, decision(), None) == {}


def test_a_persons_own_correction_adds_no_release_fields():
    assert enriched_tags({}, decision(origin='manual'), FACTS) == {}


def test_no_position_without_a_known_track_number():
    assert 'tracknumber' not in ''.join(enriched_tags({}, decision(), {k: v for k, v in FACTS.items() if k != 'tracknumber'}))


# ── the writer: fill only ────────────────────────────────────────────────────

def test_fill_only_keys_set_an_empty_field_and_keep_a_filled_one(tmp_path):
    path = tmp_path / 'a.mp3'
    write_mp3(path, seed=1, tags={'title': 'T', 'artist': 'A', 'album': 'B', 'tracknumber': '9'})
    assert write_tags(str(path), {'+tracknumber': '3/12', '+discnumber': '2/2', '+date': '2001', '+albumartist': 'The Band',
                                  '+isrc': 'USRC17607839'})
    audio = EasyID3(str(path))
    assert audio['tracknumber'] == ['9'] and audio['discnumber'] == ['2/2'] and audio['date'] == ['2001']
    assert audio['albumartist'] == ['The Band'] and audio['isrc'] == ['USRC17607839']


def test_a_plain_key_still_sets_and_a_fill_key_never_overrides_it(tmp_path):
    path = tmp_path / 'b.mp3'
    write_mp3(path, seed=2, tags={'title': 'T', 'artist': 'A', 'album': 'B'})
    write_tags(str(path), {'album': 'New', '+album': 'Ignored', '+bogus': 'x', '+title': 'x'})
    audio = EasyID3(str(path))
    assert audio['album'] == ['New'] and audio['title'] == ['T'] and 'bogus' not in audio


def test_other_tags_and_audio_are_untouched(tmp_path):
    path = tmp_path / 'c.mp3'
    write_mp3(path, seed=3, tags={'title': 'T', 'artist': 'A', 'album': 'B'})
    before = ID3(str(path)).pprint()
    write_tags(str(path), {'+tracknumber': '1/2'})
    after = ID3(str(path)).pprint()
    assert before.split('\n')[:3] == after.split('\n')[:3] and 'TRCK=1/2' in after
