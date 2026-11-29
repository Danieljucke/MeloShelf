"""Page-level copy and catalog checks for the views that have no structure tests of their own."""

from pathlib import Path

PAGE = Path(__file__).resolve().parents[1] / 'src' / 'meloshelf' / 'presentation' / 'web' / 'index.html'


def test_the_page_no_longer_claims_originals_are_never_changed():
    page = PAGE.read_text(encoding='utf-8')
    assert 'ORIGINALS ARE NEVER CHANGED' not in page.upper()


def test_artist_counts_use_singular_and_plural_forms_in_every_language():
    import json
    web = PAGE.parent
    page = PAGE.read_text(encoding='utf-8')
    for key in ('lib.card.albums', 'lib.card.songs'):
        assert f"TN('{key}'" in page, f'{key} must be pluralised (a profile with one album must not say "1 albums")'
        for catalog in sorted((web / 'i18n').glob('*.json')):
            data = json.loads(catalog.read_text(encoding='utf-8'))
            assert key + '.one' in data and key + '.other' in data and key not in data, (catalog.name, key)
    english = json.loads((web / 'i18n' / 'en.json').read_text(encoding='utf-8'))
    assert english['lib.card.songs.one'] == '1 song' and english['lib.card.albums.one'] == '1 album'


def test_the_confirmation_says_so_and_offers_no_move_when_there_is_nothing_to_move():
    import json
    page = PAGE.read_text(encoding='utf-8')
    assert "T('org.confirm.none'" in page and "$('orgGo').disabled=" in page
    for catalog in sorted((PAGE.parent / 'i18n').glob('*.json')):
        assert json.loads(catalog.read_text(encoding='utf-8')).get('org.confirm.none'), catalog.name
    block = page[page.index("T('org.confirm.none'") - 200:page.index("T('org.confirm.none'")]
    assert 'p.total' in block and 'UI.confirm' not in block


def test_a_missing_fpcalc_is_explained_on_the_first_screen_with_the_official_link_and_a_recheck_without_restart():
    import json
    page = PAGE.read_text(encoding='utf-8')
    assert 'id="orgSetupLink" href="https://acoustid.org/chromaprint"' in page and 'rel="noopener noreferrer"' in page.split('id="orgSetupLink"')[1][:200]
    assert 'id="orgSetupRecheck"' in page and "$('orgSetupRecheck').onclick" in page
    assert "api('/api/config')" in page.split("$('orgSetupRecheck').onclick")[1][:200], 'rechecks the computer, not a cached answer'
    for catalog in sorted((PAGE.parent / 'i18n').glob('*.json')):
        data = json.loads(catalog.read_text(encoding='utf-8'))
        for key in ('org.setup.recheck', 'org.setup.download', 'org.setup.fpcalc_help'):
            assert data.get(key), (catalog.name, key)
    english = json.loads((PAGE.parent / 'i18n' / 'en.json').read_text(encoding='utf-8'))
    assert 'still organizes' in english['org.setup.fpcalc_help'] and 'restart' in english['org.setup.fpcalc_help']
