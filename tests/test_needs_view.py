"""Needs Review: quick fixes that settle whole groups, a 20-per-page list, a sort in batches of 500 and Undo.
The screen is checked on the page source; its behaviour runs in the browser."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / 'src' / 'meloshelf' / 'presentation' / 'web'
PAGE = (WEB / 'index.html').read_text(encoding='utf-8')
CATALOGS = {path.stem: json.loads(path.read_text(encoding='utf-8')) for path in sorted((WEB / 'i18n').glob('*.json'))}
REMOVED_KEYS = ('need.save', 'need.save_all', 'need.preview.title', 'need.preview.apply', 'need.preview.back',
                'need.preview.overwrite', 'need.preview.counts', 'need.bar.modified', 'need.bar.modified.one',
                'need.bar.modified.other', 'need.bar.incomplete', 'need.report.title', 'need.report.moved',
                'need.report.skipped', 'need.report.failed', 'need.report.retry', 'need.running', 'need.cand.because',
                'need.cand.filename', 'need.use', 'need.order.ask', 'need.empty', 'need.why.tag', 'need.why.folder',
                'need.why.recurring', 'need.why.known_artist')


def needs_section() -> str:
    start = PAGE.index('<section data-v="needs"')
    return PAGE[start:PAGE.index('</section>', start)]


def block(start_marker: str) -> str:
    """The text of one function or const block, from its marker to the matching closing brace."""
    start = PAGE.index(start_marker)
    depth = 0
    for index in range(start, len(PAGE)):
        char = PAGE[index]
        if char == '{':
            depth += 1
        elif char == '}':
            depth -= 1
            if depth == 0:
                return PAGE[start:index + 1]
    raise AssertionError(f'no end for {start_marker}')


def test_review_view_renders_groups_before_the_list():
    section = needs_section()
    assert section.index('id="needFixes"') < section.index('id="needRows"')
    assert section.index('id="needRows"') < section.index('id="needPager"')


def test_resolve_many_is_chunked_at_500():
    assert re.search(r'const NEED_CHUNK\s*=\s*500\b', PAGE)
    sort = block('async function needSortInto(')
    assert 'NEED_CHUNK' in sort and 'i+=NEED_CHUNK' in sort
    assert "api('/api/organize/resolve-many'" in sort
    assert 'needWaitBatch(' in sort, 'each chunk is waited for before the next one starts'
    wait = block('async function needWaitBatch(')
    assert "api('/api/organize/status')" in wait and 'st.running' in wait and 'batch_id' in wait


def test_sort_and_leave_offer_undo():
    run = block('async function needRun(')
    assert 'needSortInto(' in run and 'needAnnounce(' in run
    assert "api('/api/organize/review/dismiss'" in run
    announce = block('function needAnnounce(')
    assert 'toast(' in announce and 'needUndoRun(' in announce
    undo = block('async function needUndoRun(')
    assert "api('/api/organize/review/undo'" in undo and 'reverse()' in undo
    assert "api('/api/organize/review/dismiss'" in undo and 'undo:true' in undo
    assert 'tags_kept' in undo, 'tags kept are reported in the follow-up toast'
    assert 'moved_back' in undo


def test_page_size_is_20():
    assert re.search(r'const NEED_PER\s*=\s*20\b', PAGE)
    assert 'needPage*NEED_PER' in block('function needRenderRows('), 'the list shows one page at a time'


def test_no_per_card_save_button():
    assert 'need-save' not in PAGE and 'needSaveAll' not in PAGE and 'needList' not in PAGE
    assert 'need.save' not in PAGE.replace('need.save_all', '')
    for name, data in CATALOGS.items():
        assert not [key for key in data if key == 'need.save' or key.startswith('need.save.')], name
    assert 'data-i18n="need.save' not in needs_section()


def test_drafts_autosave_under_the_existing_key():
    assert "'meloshelf.needdraft'" in PAGE
    assert 'localStorage.setItem' in block('const needPersist=')


def test_after_any_change_the_review_is_fetched_again_and_the_badge_follows_counts():
    load = block('async function fetchNeeds(')
    assert "api('/api/organize/review')" in load and 'setBadge(' in load and 'counts.waiting' in load
    assert 'loadNeeds()' in block('async function needRun(') or 'fetchNeeds()' in block('async function needRun(')
    assert 'loadNeeds()' in block('async function needUndoRun(')
    assert 'loadNeeds()' in block('async function needKeep(')


def test_quick_fixes_are_rendered_from_groups_keyed_by_group_key():
    fixes = block('function needRenderFixes(')
    assert 'needGroups' in fixes and 'g.key' in fixes and 'data-key' in fixes
    for kind in ('artist_title', 'folder', 'no_name'):
        assert f"'{kind}'" in fixes, kind
    assert "api('/api/organize/review/dismiss'" in block('async function needKeep(')


def test_artist_title_swap_reverses_the_whole_group_reading():
    reading = block('function needReading(')
    assert "source==='filename'" in reading and "order==='artist_title'" in reading
    assert 'swapped' in reading


def test_the_action_bar_shows_ready_and_waiting_and_both_actions():
    section = needs_section()
    for marker in ('id="needReady"', 'id="needWaiting"', 'id="needLeave"', 'id="needSort"', 'class="action-bar"'):
        assert marker in section, marker


def test_the_song_list_uses_the_shared_player_and_combo_without_native_controls():
    section = needs_section()
    for tag in ('<audio', '<select', 'type="checkbox"', 'type="range"', 'controls'):
        assert tag not in section, tag
    rows = block('function needRenderRows(')
    assert 'UI.player(' in rows and 'UI.combo(' in rows


def test_empty_state_shows_when_nothing_is_waiting():
    section = needs_section()
    assert 'id="needEmpty"' in section and 'class="card empty"' in section
    assert "needEmpty').hidden" in block('function needRenderAll(')


def test_player_reports_failure_only_after_play_and_stays_silent_before():
    player = block('function player(root,src)')
    assert 'pressed' in player and "tx('ui.unavailable'" in player
    assert "tx('err.audio_unplayable'" in player


def test_home_busy_state_only_touches_home_controls():
    assert "document.querySelectorAll('#homeForm [data-pick]')" in PAGE
    assert "document.querySelectorAll('[data-pick]').forEach(b=>{b.disabled" not in PAGE


def test_removed_need_keys_are_gone_from_every_catalog_and_page():
    for key in REMOVED_KEYS:
        assert f'"{key}"' not in PAGE, key
        for name, data in CATALOGS.items():
            assert key not in data, (name, key)


def test_every_needs_key_exists_in_all_eight_catalogs():
    keys = set(re.findall(r"T\('(need\.[a-z_.]+)'", PAGE)) | set(re.findall(r'data-i18n="(need\.[^"]+)"', PAGE))
    keys |= set(re.findall(r"TN\('(need\.[a-z_.]+)'", PAGE)) | {'ui.unavailable'}
    assert len(CATALOGS) == 8 and {'en', 'fr', 'es', 'pt', 'ja', 'zh-Hans', 'ko', 'hi'} == set(CATALOGS)
    for name, data in CATALOGS.items():
        for key in keys:
            if key.endswith('.one') or key.endswith('.other'):
                continue
            if key + '.one' in data or key + '.other' in data:
                assert key + '.one' in data and key + '.other' in data, (name, key)
            else:
                assert data.get(key), (name, key)


def test_a_folder_fix_gives_untitled_songs_their_file_name_as_title():
    apply = block('function needApplyFolder(')
    assert 'needStem(p)' in apply and 'd.title' in apply
    assert "const needStem" in PAGE


def test_leave_reloads_before_it_computes_the_rest():
    run = block('async function needRun(')
    assert run.index('needSortInto(') < run.index('await fetchNeeds()') < run.index('const rest=')


def test_a_failed_sort_shows_its_error_inline_and_never_silently():
    run = block('async function needRun(')
    assert 'failure' in run and 'needSetNotice(' in run
    assert 'id="needNotice"' in needs_section()


def test_conflicts_offer_a_replace_switch_sent_only_with_the_next_sort():
    rows = block('function needRenderRows(')
    assert 'role="switch"' in rows and 'data-overwrite' in rows and 'conflict_existing_decision' in rows
    assert 'overwrite:!!needOverwrite[it.path]' in block('async function needSortInto(')
    assert "delete needOverwrite[x.path]" in block('async function needSortInto(')
    for name, data in CATALOGS.items():
        assert data.get('need.overwrite'), name


def test_a_applied_quick_fix_shows_a_done_line_with_undo():
    fixes = block('function needRenderFixes(')
    assert 'fix-done' in fixes and 'data-act="undo"' in fixes
    assert 'needUndoFix(' in PAGE


def test_the_toast_sits_above_the_action_bar_on_this_screen():
    assert 'body[data-route="needs"] .toast' in PAGE
    assert '--need-bar-h' in PAGE


def test_the_eyebrow_is_gone_from_needs_and_its_key_too():
    assert 'need.eyebrow' not in needs_section()
    for name, data in CATALOGS.items():
        assert 'need.eyebrow' not in data, name


def test_a_failed_leave_fetch_skips_the_dismiss_and_the_announce_and_shows_the_error():
    run = block('async function needRun(')
    assert 'await fetchNeeds()' in run and 'skipAnnounce=true' in run
    assert run.index('await fetchNeeds()') < run.index("api('/api/organize/review/dismiss'")
    assert 'if(!skipAnnounce' in run and 'needSetNotice(errorText(failure))' in run


def test_a_partial_failure_uses_the_same_friendly_text_as_report():
    assert PAGE.count('const errorText=') == 1
    assert 'const report=err=>toast(errorText(err))' in PAGE


def test_leave_sends_the_rest_in_chunks_of_500():
    run = block('async function needRun(')
    loop = "for(let i=0;i<rest.length;i+=NEED_CHUNK)"
    assert loop in run and 'rest.slice(i,i+NEED_CHUNK)' in run
    assert "api('/api/organize/review/dismiss',{paths:chunk})" in run
    assert run.index(loop) < run.index("api('/api/organize/review/dismiss',{paths:chunk})")
    assert 'run.dismissed.push(...chunk)' in run, 'only saved chunks are remembered for Undo'
    assert "api('/api/organize/review/dismiss',{paths:rest" not in run, 'no single request carries every waiting song'


def test_undo_takes_dismissals_back_in_chunks_and_reports_each_step():
    undo = block('async function needUndoRun(')
    assert 'run.dismissed.slice(i,i+NEED_CHUNK)' in undo
    assert "api('/api/organize/review/dismiss',{paths:chunk,undo:true})" in undo
    assert "api('/api/organize/review/undo',{batch_id:id})" in undo
    assert 'r.failed' in undo and 'failed+=' in undo, 'files that could not go back are counted'
    assert 'run.movedBy[id]' in undo, 'a batch whose undo request fails is counted from what it moved'
    assert 'catch(err){stuck+=chunk.length' in undo and 'catch(err){' in undo
    assert 'failure=failure||err' in undo, 'one failure does not stop the remaining steps'
    assert "TN('need.undo.failed'" in undo and "TN('need.undo.stuck'" in undo and "T('need.undo.reason'" in undo
    assert 'errorText(failure)' in undo, 'the reason is the server error text, not a generic message'
    assert 'unexpected' not in undo


def test_a_sort_records_how_many_songs_each_batch_moved():
    sort = block('async function needSortInto(')
    assert 'run.movedBy[started.batch_id]=' in sort
    assert 'movedBy:{}' in block('async function needRun(')
