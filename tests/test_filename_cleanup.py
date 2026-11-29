"""More ways people and download sites write file names. Each still only suggests text; it never proves identity."""
import pytest

from meloshelf.domain.fallback import parse_filename


@pytest.mark.parametrize('name', [
    'Burna Boy – Last Last.mp3',          # en dash
    'Burna Boy — Last Last.mp3',          # em dash
    'Burna Boy–Last Last.mp3',            # en dash without spaces
    'Burna Boy -- Last Last.mp3',
    'Burna Boy ~ Last Last.mp3',
    'Burna Boy | Last Last.mp3',
    'Burna Boy- Last Last.mp3',           # a space on one side only
    'Burna Boy -Last Last.mp3',
    'Burna.Boy-Last.Last.mp3',            # dots used as spaces
    'Burna+Boy+-+Last+Last.mp3',          # plus signs used as spaces
    'Burna_Boy-Last_Last.mp3',            # underscores with a bare dash
])
def test_other_separators_split_artist_and_title(name):
    parsed = parse_filename(name)
    assert (parsed.artist, parsed.title) == ('Burna Boy', 'Last Last')


def test_a_dash_inside_a_spaced_name_is_not_taken_for_a_separator():
    parsed = parse_filename('Jay-Z Empire State.mp3')
    assert parsed.artist == '' and parsed.title == 'Jay-Z Empire State'


def test_stand_by_me_is_not_split_on_by():
    parsed = parse_filename('Stand by Me.mp3')
    assert parsed.artist == '' and parsed.title == 'Stand by Me'


@pytest.mark.parametrize('name, track, title', [
    ('01-Last Last.mp3', 1, 'Last Last'),
    ('(07) Last Last.mp3', 7, 'Last Last'),
    ('[12] Last Last.mp3', 12, 'Last Last'),
    ('1-03 Last Last.mp3', 3, 'Last Last'),
])
def test_more_track_number_forms_are_recorded_and_removed(name, track, title):
    parsed = parse_filename(name)
    assert parsed.track_number == track and parsed.title == title and parsed.artist == ''


def test_disc_and_track_are_both_read():
    parsed = parse_filename('2-05 Last Last.mp3')
    assert parsed.disc_number == 2 and parsed.track_number == 5


def test_a_track_number_before_artist_and_title_is_removed():
    parsed = parse_filename('01 - Burna Boy - Last Last.mp3')
    assert (parsed.track_number, parsed.artist, parsed.title) == (1, 'Burna Boy', 'Last Last')


def test_an_artist_made_of_digits_is_still_an_artist():
    parsed = parse_filename('116 - Big Wave.mp3')
    assert parsed.artist == '116' and parsed.track_number is None


@pytest.mark.parametrize('name', [
    'Burna Boy - Last Last [www.naijaloaded.com].mp3',
    'Burna Boy - Last Last (www.site.net).mp3',
    'Burna Boy - Last Last @Naijaloaded.mp3',
    'Burna Boy - Last Last (Official HD Video).mp3',
    'Burna Boy - Last Last (Official Lyric Video).mp3',
    'Burna Boy - Last Last (Official Visualizer).mp3',
    'Burna Boy - Last Last (Visualiser).mp3',
    'Burna Boy - Last Last [HD].mp3',
    'Burna Boy - Last Last HQ.mp3',
    'Burna Boy - Last Last (4K).mp3',
    'Burna Boy - Last Last (Clip officiel).mp3',
    'Burna Boy - Last Last (Audio Officiel).mp3',
    'Burna Boy - Last Last (Vidéo officielle).mp3',
    'Burna Boy - Last Last (Audio Oficial).mp3',
    'Burna Boy - Last Last (Video Oficial).mp3',
    'Burna Boy - Last Last (Paroles).mp3',
    'Burna Boy - Last Last (Letra).mp3',
    'Burna Boy - Last Last - Copy.mp3',
    'Burna Boy - Last Last - Copie (2).mp3',
    'Burna Boy - Last Last (1).mp3',
])
def test_more_presentation_noise_is_removed_and_recorded(name):
    parsed = parse_filename(name)
    assert (parsed.artist, parsed.title) == ('Burna Boy', 'Last Last')
    assert parsed.removed, 'what was removed is listed so a person can see it'


def test_a_version_word_is_kept_while_noise_around_it_goes():
    parsed = parse_filename('Burna Boy - Last Last (Remastered 2022) [HD].mp3')
    assert parsed.title == 'Last Last (Remastered 2022)'


@pytest.mark.parametrize('name, artist, featured', [
    ('Burna Boy featuring Ed Sheeran - For My Hand.mp3', 'Burna Boy', ('Ed Sheeran',)),
    ('Burna Boy ft Ed Sheeran - For My Hand.mp3', 'Burna Boy', ('Ed Sheeran',)),
    ('Burna Boy x Ed Sheeran - For My Hand.mp3', 'Burna Boy', ('Ed Sheeran',)),
    ('Burna Boy X Ed Sheeran - For My Hand.mp3', 'Burna Boy', ('Ed Sheeran',)),
    ('Malcolm X - For My Hand.mp3', 'Malcolm X', ()),
])
def test_more_ways_of_crediting_a_guest(name, artist, featured):
    parsed = parse_filename(name)
    assert parsed.artist == artist and parsed.featured == featured and parsed.title == 'For My Hand'


def test_an_all_capitals_title_gets_normal_capitals():
    parsed = parse_filename("BURNA BOY - DON'T LET ME DROP (REMIX).mp3")
    assert parsed.artist == 'Burna Boy'
    assert parsed.title == "Don't Let Me Drop (Remix)"


def test_a_one_word_capitals_title_is_left_alone():
    assert parse_filename('Muse - DNA.mp3').title == 'DNA'
