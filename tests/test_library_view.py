"""Library and Artist pages: an artist grid with search, sort and a waiting banner; artist pages with albums, covers and
inline playback. Structure and rules are checked on the page source; behaviour is checked in a browser."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / 'src' / 'meloshelf' / 'presentation' / 'web'
PAGE = (WEB / 'index.html').read_text(encoding='utf-8')
LANGS = ['en', 'fr', 'es', 'pt', 'ja', 'zh-Hans', 'ko', 'hi']
CATALOGS = {lang: json.loads((WEB / 'i18n' / f'{lang}.json').read_text(encoding='utf-8')) for lang in LANGS}


def section(name):
    start = PAGE.index(f'<section data-v="{name}"')
    return PAGE[start:PAGE.index('</section>', start)]


def app_script():
    start = PAGE.index('<script id="meloshelf-app">')
    return PAGE[start:PAGE.index('</script>', start)]


def function_text(script, header, size=900):
    start = script.index(header)
    return script[start:start + size]


def screens_css():
    return re.search(r'<style id="ms-screens">(.*?)</style>', PAGE, re.S).group(1)


def luminance(hex_colour):
    channels = [int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def test_library_has_search_sort_and_banner():
    library = section('library')
    assert 'id="libSearch"' in library and 'type="search"' in library
    sort = library[library.index('id="libSort"'):]
    for value in ('az', 'recent', 'most'):
        assert f'data-value="{value}"' in sort, value
    assert 'id="libBanner"' in library and 'href="#needs"' in library, 'the banner leads to Needs Review'
    assert 'libBanner' in function_text(app_script(), 'function setBadge', 400), 'setBadge drives the banner'


def test_missing_cover_shows_initials_not_text():
    assert 'No cover found' not in PAGE
    assert 'lib.art.missing' not in CATALOGS['en'], 'the old text is gone from every catalog'
    cover = function_text(app_script(), 'function coverHtml(', 700)
    assert 'initials(' in cover, 'an album without a cover is an initials tile'


def test_unknown_album_is_labelled_songs_without_an_album():
    assert CATALOGS['en']['artist.songs_no_album'] == 'Songs without an album'
    script = app_script()
    assert "'Unknown Album'" in script, 'the on-disk folder name is recognised; only the label changes'
    assert "T('artist.songs_no_album'" in script


def test_avatar_colours_are_a_fixed_list_of_eight_that_pass_contrast_with_white():
    script = app_script()
    listed = re.search(r'const AVATAR_COLOURS=\[([^\]]*)\]', script)
    assert listed, 'a fixed colour list'
    colours = re.findall(r"'(#[0-9a-fA-F]{6})'", listed.group(1))
    assert len(colours) == 8
    for colour in colours:
        assert (1.05) / (luminance(colour) + 0.05) >= 4.5, colour
    assert 'linear-gradient' not in PAGE[PAGE.index('<section data-v="library"'):PAGE.index('<section data-v="qa"')]


def test_artist_photographs_keep_object_fit_cover():
    assert re.search(r'\.avatar img\{[^}]*object-fit:cover', screens_css()), 'photos fill the circle without distortion'


def test_the_back_link_returns_to_library():
    artist = section('artist')
    assert 'href="#library"' in artist
    assert CATALOGS['en']['artist.back'] == 'Back to Library'


def test_the_merge_button_is_not_on_the_library_page():
    library = section('library')
    assert 'consCheck' not in library and 'cons.check' not in library


def test_library_guards_missing_fields_and_shows_an_empty_state():
    listing = function_text(app_script(), 'function libraryArtists(', 400)
    assert 'Array.isArray(v.artists)' in listing, 'demo mode answers {} and must not throw'
    library = section('library')
    assert 'id="libEmpty"' in library and 'id="libGoHome"' in library


def test_library_and_artist_pages_use_no_native_controls():
    for name in ('library', 'artist'):
        body = section(name)
        assert '<audio' not in body and '<select' not in body and 'type="checkbox"' not in body, name


def test_artist_page_lists_songs_where_the_artist_is_a_guest_and_hides_it_when_empty():
    script = app_script()
    assert 'p.collaborations' in script and "T('artist.featured'" in script
    for lang in LANGS:
        assert CATALOGS[lang]['artist.featured'].strip(), lang


def test_artist_header_counts_come_from_the_same_library_entry_as_the_card():
    load = function_text(app_script(), 'async function loadProfile(', 1200)
    assert "api('/api/organize/library')" not in load and 'libMeta(card)' in load
    assert 'const avatar=' not in load, 'the header avatar variable does not shadow anything'


def test_artist_navigation_clears_stale_content_and_ignores_old_responses():
    script = app_script()
    load = script[script.index('async function loadProfile('):script.index('// Consolidation of collaboration folders')]
    assert 'const generation=++profileGeneration' in load
    assert "$('artistName').textContent=name" in load
    assert 'artist-skeleton' in load
    assert 'if(generation!==profileGeneration)return' in load
    assert 'if(generation!==profileGeneration)return' in load[load.index('}catch(err){'):]
    assert 'profileGeneration++' in script[script.index('function show('):script.index('function route()')]


def test_library_artist_search_matches_artist_names_only():
    render = function_text(app_script(), 'function renderLibrary()', 1100)
    assert "a.name.toLowerCase().includes(q)" in render
    assert 'a.albums.some' not in render


def test_artist_cards_use_cached_photos_without_waiting_for_them():
    script = app_script()
    library = script[script.index('async function loadLibrary()'):script.index('function renderLibrary()')]
    render = function_text(script, 'function renderLibrary()', 1600)
    assert 'renderLibrary();' in library
    assert 'loadLibraryPhotos();' in library
    assert library.index('renderLibrary();') < library.index('loadLibraryPhotos();')
    assert '/api/artist-identities?limit=300&offset=' in script
    assert 'libPhotos.get(' in render
    assert 'loading="lazy"' in render


def test_the_summary_is_plural_aware_in_every_language():
    script = app_script()
    assert "TN('lib.count.artists'" in script and "TN('lib.card.songs'" in script
    for lang in LANGS:
        assert CATALOGS[lang]['lib.count.artists.one'] and CATALOGS[lang]['lib.count.artists.other'], lang


def test_a_header_image_is_only_https_or_this_services_own_api_path():
    script = app_script()
    assert r"const imageUrl=u=>/^\/api\//.test(u||'')?u:httpsUrl(u)" in script
    assert 'imageUrl(p.image' in script


def test_artist_page_plays_tracks_through_the_shared_player():
    script = app_script()
    assert 'UI.player(' in script
    assert '/api/audio?path=' in script
