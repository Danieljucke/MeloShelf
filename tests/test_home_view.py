"""Home: organize, confirm, progress and result. The screen is checked on the page source; its behaviour runs in the browser."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / 'src' / 'meloshelf' / 'presentation' / 'web'
PAGE = (WEB / 'index.html').read_text(encoding='utf-8')
CATALOGS = {path.stem: json.loads(path.read_text(encoding='utf-8')) for path in sorted((WEB / 'i18n').glob('*.json'))}
CARDS = ['homeSetup', 'homeForm', 'homeProgress', 'homeResult', 'homeSummary']


def home_section() -> str:
    start = PAGE.index('<section data-v="home"')
    return PAGE[start:PAGE.index('</section>', start)]


def card(card_id: str) -> str:
    section = home_section()
    start = section.index(f'id="{card_id}"')
    later = [section.index(f'id="{other}"') for other in CARDS if f'id="{other}"' in section and section.index(f'id="{other}"') > start]
    return section[start:min(later) if later else len(section)]


def function_body(name: str, length: int = 2400) -> str:
    start = PAGE.index(f'function {name}(')
    return PAGE[start:start + length]


def complete_function(name: str) -> str:
    start = PAGE.index(f'function {name}(')
    following = re.search(r'\n  (?:async )?function \w+\(', PAGE[start + 1:])
    return PAGE[start:start + 1 + following.start()] if following else PAGE[start:]


def test_home_has_one_primary_button_per_state():
    for state in ('homeForm', 'homeProgress', 'homeResult'):
        assert card(state).count('btn-primary') == 1, state
    assert 'btn-primary' in card('homeForm') and 'id="orgGo"' in card('homeForm')


def test_confirm_lists_review_count_and_safety_sentence_from_i18n():
    assert 'UI.confirm(' in PAGE
    confirm = function_body('orgBegin', 3000)
    assert "T('home.confirm.safety'" in confirm
    assert '{n}' in CATALOGS['en']['home.confirm.check.other'] and 'Songs to check' in CATALOGS['en']['home.confirm.check.other']
    assert 'moved, not copied' in CATALOGS['en']['home.confirm.safety']
    assert 'p.review' in confirm and 'p.total' in confirm


def test_result_primary_action_depends_on_review_count():
    result = complete_function('paintResult')
    assert re.search(r'waiting\s*>\s*0', result), 'the button depends on the number waiting'
    assert "TN('home.result.help'" in result and "T('home.result.open'" in result


def test_no_layout_shifting_header_line():
    section = home_section()
    assert '<h1' in section
    head = section[:section.index('<h1')]
    assert 'Folder' not in head and 'org.folders' not in head and 'org.source' not in head


def test_home_uses_native_free_controls_and_no_path_inputs():
    section = home_section()
    for tag in ('<input', '<select', 'type="checkbox"', 'type="range"', '<audio'):
        assert tag not in section, tag
    assert 'id="orgSource"' not in PAGE and 'id="orgDest"' not in PAGE


def test_folders_come_from_the_server_and_changes_are_checked_by_a_preview():
    assert "api('/api/organize/folders')" in PAGE
    assert "api('/api/organize/pick'" in PAGE
    assert "api('/api/organize/preview'" in function_body('homeCheck', 800)


def test_every_home_key_exists_in_all_eight_catalogs():
    keys = set(re.findall(r"T\('(home\.[a-z.]+)'", PAGE)) | set(re.findall(r'data-i18n="(home\.[^"]+)"', PAGE))
    keys |= set(re.findall(r"TN\('(home\.[a-z.]+)'", PAGE))
    assert len(CATALOGS) == 8 and {'en', 'fr', 'es', 'pt', 'ja', 'zh-Hans', 'ko', 'hi'} == set(CATALOGS)
    for name, data in CATALOGS.items():
        for key in keys:
            if key.endswith('.one') or key.endswith('.other'):
                continue
            if key + '.one' in data or key + '.other' in data:
                assert key + '.one' in data and key + '.other' in data, (name, key)
            else:
                assert data.get(key), (name, key)


def test_removed_organize_keys_are_gone_from_every_catalog():
    for key in ('org.folders', 'org.source', 'org.dest', 'org.intro', 'org.eyebrow', 'org.breakdown', 'org.counts',
                'org.confirm.body', 'org.confirm.facts', 'org.stat.total'):
        for name, data in CATALOGS.items():
            assert key not in data, (name, key)


def test_confirm_counts_come_from_the_preview_with_plural_forms_in_every_catalog():
    confirm = function_body('orgBegin', 3000)
    assert 'p.ready' in confirm and 'p.will_recognise' in confirm and 'p.review' in confirm
    assert "TN('home.confirm.sorted'" in confirm and "TN('home.confirm.recognise'" in confirm and "TN('home.confirm.check'" in confirm
    assert 'checks:true' in confirm
    for name, data in CATALOGS.items():
        for key in ('home.confirm.sorted', 'home.confirm.recognise', 'home.confirm.check'):
            assert key + '.one' in data and key + '.other' in data and key not in data, (name, key)


def test_sorted_tile_counts_only_songs_placed_in_artist_and_album_folders():
    result = function_body('paintResult', 1800)
    assert re.search(r"resSorted'\)\.textContent=num\(s\.organized", result)


def test_progress_steps_follow_the_server_order():
    labels = re.findall(r'<span data-i18n="(home\.step\.[a-z]+)"', card('homeProgress'))
    assert labels == ['home.step.find', 'home.step.recognise', 'home.step.covers', 'home.step.move']
    assert 'i<cur' in function_body('paintProgress', 2000)


def test_the_folders_are_snapshotted_once_and_change_buttons_are_off_while_busy():
    begin = complete_function('orgBegin')
    assert "const folders={...homeFolders,merge:$('mergeMode').getAttribute('aria-checked')==='true'}" in begin
    assert 'orgStartRun(folders)' in begin
    assert 'homeBusyChange(1)' in begin
    assert 'b.disabled=homeBusy>0' in PAGE


def test_confirm_hides_a_count_line_whose_count_is_zero_and_keeps_the_safety_line():
    confirm = function_body('orgBegin', 3000)
    assert "if(ready>0)lines.push(TN('home.confirm.sorted'" in confirm
    assert "if(recognise>0)lines.push(TN('home.confirm.recognise'" in confirm
    assert "if(review>0)lines.push(TN('home.confirm.check'" in confirm
    assert "lines.push(T('home.confirm.safety'" in confirm, 'the safety sentence is always shown'
    assert 'const lines=[TN(' not in confirm
