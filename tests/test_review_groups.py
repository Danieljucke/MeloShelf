"""Needs Review: generic file names, known-artist matching and the grouping of waiting songs. Pure functions, no files."""
from meloshelf.domain.organize import REVIEW_FOLDER
from meloshelf.domain.review_groups import group_review_items, is_generic_name, match_known_artist


def reading(title, artist):
    return {'title': title, 'artist': artist, 'source': 'filename', 'order': 'artist_title', 'evidence': '', 'ambiguous': False}


def item(name, folder='', candidates=()):
    return {'path': f'/Organized/{REVIEW_FOLDER}/{name}', 'name': name, 'origin_folder': folder, 'candidates': list(candidates)}


def test_generic_names():
    for stem in ['01', 'track07', 'Track 12', 'AUD-20240101-WA0003', 'New Recording 4', 'untitled', 'rec_0045',
                 'audio_2023_11_02']:
        assert is_generic_name(stem), stem
    for stem in ['Windfall', 'Quiet Orchard - Late Bloom']:
        assert not is_generic_name(stem), stem


def test_known_artist_match():
    known = ['The Quiet Orchard', 'Kite Theory']
    assert match_known_artist('Quiet Orchard', known) == 'The Quiet Orchard'
    assert match_known_artist('kite-theory', known) == 'Kite Theory'
    assert match_known_artist('Mara', known) is None


def test_groups_are_exclusive_and_ordered():
    items = [
        item('Quiet Orchard - Late Bloom.mp3', 'Singles', [reading('Late Bloom', 'Quiet Orchard')]),
        item('Kite Theory - Windfall.mp3', 'Singles', [reading('Windfall', 'Kite Theory')]),
        item('Mara - Sky.mp3', 'Singles', [reading('Sky', 'Mara')]),
        item('AUD-20240101-WA0003.mp3', 'WhatsApp Audio'),
        item('AUD-20240101-WA0004.mp3', 'WhatsApp Audio'),
        item('Voice note one.mp3', 'WhatsApp Audio'),
        item('Voice note two.mp3', 'WhatsApp Audio'),
        item('track07.mp3', ''),
        item('untitled.mp3', ''),
        item('Windfall.mp3', 'Other'),
    ]
    groups = group_review_items(items, ['The Quiet Orchard', 'Kite Theory'])
    assert [g['kind'] for g in groups] == ['artist_title', 'folder', 'no_name']
    assert [g['size'] for g in groups] == [3, 4, 2]
    paths = [p for g in groups for p in g['paths']]
    assert len(paths) == len(set(paths)), 'no path is in two groups'
    assert f'/Organized/{REVIEW_FOLDER}/Windfall.mp3' not in paths, 'the leftover song is in no group'
    assert [g['key'] for g in groups] == ['artist_title', 'WhatsApp Audio', 'no_name']


def test_artist_title_example_uses_the_library_spelling():
    items = [item('Quiet Orchard - Late Bloom.mp3', 'Singles', [reading('Late Bloom', 'Quiet Orchard')])]
    group = group_review_items(items, ['The Quiet Orchard'])[0]
    assert group['key'] == 'artist_title'
    assert group['examples'] ==[{'name': 'Quiet Orchard - Late Bloom.mp3', 'title': 'Late Bloom',
                                  'artist': 'The Quiet Orchard', 'matched': True}]


def test_small_folders_do_not_form_a_group():
    items = [item('Voice note one.mp3', 'Pair'), item('Voice note two.mp3', 'Pair')]
    assert group_review_items(items, []) == []
