"""Settings screen: plain-language guided setup, autosave, certainty mapping, and expert settings held apart.

Structure and wiring are checked on the page source; the live behaviour is exercised in a browser by the walkthrough.
"""
import json
import re
from pathlib import Path

import pytest

from meloshelf.application.ui_preferences import LANGUAGES

WEB = Path(__file__).resolve().parents[1] / 'src' / 'meloshelf' / 'presentation' / 'web'
PAGE = (WEB / 'index.html').read_text(encoding='utf-8')
ENGLISH = json.loads((WEB / 'i18n' / 'en.json').read_text(encoding='utf-8'))


def settings_section():
    start = PAGE.index('<section data-v="settings"')
    return PAGE[start:PAGE.index('</section>', start)]


def app_script():
    start = PAGE.index('<script id="meloshelf-app">')
    return PAGE[start:PAGE.index('</script>', start)]


def visible_text(markup):
    text = re.sub(r'<script.*?</script>', ' ', markup, flags=re.S)
    text = re.sub(r'<[^>]+>', ' ', text)
    return ' '.join(text.split())


def test_certainty_maps_to_thresholds_90_80_70():
    section = settings_section()
    group = re.search(r'<div class="seg"[^>]*id="certainty"[^>]*>(.*?)</div>', section, re.S).group(1)
    buttons = re.findall(r'<button class="seg-btn"[^>]*data-value="(\d+)"[^>]*>', group)
    assert buttons == ['90', '80', '70'], buttons
    labels = re.findall(r'data-i18n="(set\.cert\.[a-z]+)"', group)
    assert labels == ['set.cert.very', 'set.cert.sure', 'set.cert.fairly'], labels
    assert 'aria-checked="true"' in group.split('data-value="80"')[1][:120], 'Sure (recommended) is the default'
    script = app_script()
    assert 'CERTAINTY=[90,80,70]' in script
    assert 'reduce(' in script and 'nearestCertainty' in script, 'a stored value between two steps shows the nearest one'


def test_settings_has_no_save_buttons():
    section = settings_section()
    for button in re.findall(r'<button[^>]*>.*?</button>', section, re.S):
        assert 'save' not in visible_text(button).lower() and 'save' not in button.lower(), button[:160]
    assert 'type="submit"' not in section
    assert 'id="savedFlag"' in section and 'data-i18n="set.saved"' in section
    assert 'saveSettings' not in app_script() and 'id="saveSources"' not in section


def test_key_field_is_write_only():
    section = settings_section()
    field = re.search(r'<input[^>]*id="keySetup"[^>]*>', section).group(0)
    assert 'type="password"' in field and 'autocomplete="off"' in field
    assert 'value=' not in field, 'the key is never written into the page'
    script = app_script()
    assert not re.search(r"keySetup'\)\.value=(?!'')", script), 'the key field is never filled from the server'


def test_language_select_lists_eight_languages_in_their_own_names():
    section = settings_section()
    menu = re.search(r'id="langSelect".*?<ul class="popover"[^>]*>(.*?)</ul>', section, re.S).group(1)
    options = re.findall(r'data-value="([\w-]+)"[^>]*>([^<]+)<svg', menu)
    expected = {'en': 'English', 'fr': 'Français', 'es': 'Español', 'pt': 'Português', 'ja': '日本語',
                'zh-Hans': '简体中文', 'ko': '한국어', 'hi': 'हिन्दी'}
    assert dict(options) == expected and len(options) == 8
    assert set(expected) == set(LANGUAGES)


def test_theme_select_offers_same_as_windows_light_and_dark():
    section = settings_section()
    menu = re.search(r'id="themeSelect".*?<ul class="popover"[^>]*>(.*?)</ul>', section, re.S).group(1)
    options = re.findall(r'data-value="(\w+)"[^>]*>(?:<[^>]+>)*?([^<]+)<', menu)
    assert [value for value, _ in options] == ['system', 'light', 'dark']
    assert [ENGLISH[key] for key in ('set.theme.system', 'set.theme.light', 'set.theme.dark')] == [
        'Same as Windows', 'Light', 'Dark']


def test_changing_language_or_theme_posts_ui_preferences():
    script = app_script()
    handler = script[script.index("$('langSelect').addEventListener('pick'"):]
    assert "api('/api/ui-preferences',{language:v})" in handler[:600]
    handler = script[script.index("$('themeSelect').addEventListener('pick'"):]
    assert "api('/api/ui-preferences',{theme:v})" in handler[:600]
    assert "UI.select($('langSelect'))" in script and "UI.select($('themeSelect'))" in script


def test_setup_variant_links_to_official_pages_only():
    section = settings_section()
    setup = section[section.index('id="recogSetup"'):section.index('id="srcFanart"')]
    links = re.findall(r'<a[^>]*href="([^"]+)"', setup)
    assert links, 'the guided setup links to the download and key pages'
    assert set(links) <= {'https://acoustid.org/chromaprint', 'https://acoustid.org/new-application'}, links


def test_setup_card_shows_ready_or_guided_setup_and_steps_follow_the_configuration():
    section = settings_section()
    expert = section[section.index('id="expert"'):]
    assert 'id="recogSetup"' in expert and 'id="recogReady"' not in section
    assert 'id="step1"' in expert and 'id="step2"' in expert and 'id="keySetup"' in expert
    assert 'id="btnStep1"' in section and 'data-i18n="set.step1.recheck"' in section
    script = app_script()
    assert "$('recogSetup').hidden" not in script
    assert "'done'" in script or "classList.toggle('done'" in script


def test_recognition_configuration_has_one_settings_interface():
    section = settings_section()
    expert = section[section.index('id="expert"'):]
    assert section.count('id="keySetup"') == 1
    assert section.count('id="cfgContact"') == 1
    assert section.count('id="cfgFpcalc"') == 1
    assert 'id="cfgAcoustid"' not in section
    assert 'id="recogSetup"' in expert
    assert 'id="cfgContact"' in expert[expert.index('id="recogSetup"'):expert.index('id="srcFanart"')]
    assert 'id="cfgFpcalc"' in expert[expert.index('id="recogSetup"'):expert.index('id="srcFanart"')]


def test_settings_keeps_private_profile_path_out_of_everyday_ui():
    assert 'id="configProfile"' in settings_section()
    script = app_script()
    assert "$('configProfile').textContent" in script
    assert 'body.database' not in script[script.index('async function loadSetup()'):script.index('async function saveSetup(')]


def test_saved_key_does_not_claim_it_was_verified():
    script = app_script()
    setup = script[script.index('function renderSetup()'):script.index('function setSetupStatus(')]
    assert "keyBase+' · '+T('m.not-verified','Not verified')" in setup
    assert 'lastAcoustid?' in setup


def test_settings_contains_no_native_form_controls():
    section = settings_section()
    assert not re.search(r'<select[\s>]', section)
    assert not re.search(r'<audio[\s>]', section)
    assert not re.search(r'type="(checkbox|range)"', section)


def test_default_settings_text_avoids_the_internal_words():
    for word in ('threshold', 'heuristic', 'provider', 'fingerprint', 'queue', 'job'):
        assert word not in visible_text(settings_section()).lower(), word


def test_expert_settings_are_collapsed_and_hold_the_advanced_controls():
    section = settings_section()
    expert = re.search(r'<details[^>]*id="expert"[^>]*>', section).group(0)
    assert ' open' not in expert
    for control in ('keySetup', 'cfgContact', 'cfgFpcalc', 'srcFanart', 'srcAudiodb', 'strictChecks',
                    'reviewAmbiguous', 'consCheck'):
        assert f'id="{control}"' in section and section.index(f'id="{control}"') > section.index('id="expert"'), control


def test_tidy_collaboration_folders_moved_into_expert_settings_and_the_parked_card_is_gone():
    section = settings_section()
    assert 'data-i18n="set.tidy.button"' in section
    assert 'id="consBox"' in section and 'id="consUndo"' in section and 'id="consApply"' in section
    assert 'consHold' not in PAGE
    assert PAGE.count("$('consCheck').onclick=consPreview") == 1


def test_auto_pictures_switch_is_saved_and_starts_the_photo_and_cover_runs_after_a_completed_organize():
    section = settings_section()
    switch = re.search(r'<button[^>]*id="autoPictures"[^>]*>', section).group(0)
    assert 'role="switch"' in switch and 'aria-checked=' in switch
    script = app_script()
    assert "{auto_pictures:" in script
    assert "api('/api/artist-images/batch',{})" in script and "api('/api/albums/enrich',{})" in script
    run = script[script.index('async function renderOrg'):]
    run = run[:run.index('async function orgPoll')]
    assert "startPicturesAfterRun()" in run and "phase==='completed'" in run and "phaseBefore!=='completed'" in run


def test_artist_page_for_an_unknown_name_says_so_and_links_back_to_library():
    script = app_script()
    load = script[script.index('async function loadProfile'):]
    load = load[:load.index('// Consolidation of collaboration folders')]
    assert 'status===404' in load and 'artist.not_found' in load and 'href="#library"' in load
    assert 'artist.not_found' in ENGLISH


def test_every_setting_key_the_screen_sends_is_one_the_store_accepts():
    script = app_script()
    keys = set(re.findall(r'autosave\(\{([^}]*)\}', script))
    assert keys, 'the settings screen writes through /api/settings'
    assert "api('/api/settings',change)" in script, 'every change goes through the one autosave path'
    from meloshelf.infrastructure.match_store import MatchStore
    for body in keys:
        for name in re.findall(r'(\w+):', body):
            assert name in MatchStore.AUTOMATION_KEYS, name


def test_picture_source_key_fields_are_write_only_password_inputs():
    section = settings_section()
    for field_id in ('cfgFanartProject', 'cfgFanartClient', 'cfgAudiodb'):
        field = re.search(rf'<input[^>]*id="{field_id}"[^>]*>', section).group(0)
        assert 'type="password"' in field, field_id
        assert 'value=' not in field, f'{field_id} is never pre-filled'
    script = app_script()
    assert "const credentialFields=" in script and "if(await saveSetup({[name]:value}))" in script
    assert "input.value=''" in script and "row.dataset.editing='false'" in script


def test_setup_status_text_is_translated_again_on_a_language_switch():
    assert 'id="setupStatus"' in settings_section()
    assert 'data-i18n="set.setup.checking"' in settings_section()
    assert "$('setupStatus').textContent=" not in PAGE, 'every status line goes through setSetupStatus'
    helper = re.search(r'function setSetupStatus\(key,fallback\)\{(.*?)\}', PAGE, re.S)
    assert helper and 'el.dataset.i18n=key' in helper.group(1) and 'T(key,fallback)' in helper.group(1)
    assert "setSetupStatus(lastConfig.acoustid.access_error?'aid.store_unavailable'" in PAGE
    keys = set(re.findall(r"setSetupStatus\('([a-z.A-Z-]+)'", PAGE)) | {'m.secrets-stored', 'm.no-secure-store', 'aid.store_unavailable'}
    assert keys == {'set.setup.checking', 'm.demo-setup', 'm.secrets-stored', 'm.no-secure-store', 'aid.store_unavailable'}, keys
    for name, path in ((p.stem, p) for p in sorted((WEB / 'i18n').glob('*.json'))):
        data = json.loads(path.read_text(encoding='utf-8'))
        for key in keys:
            assert data.get(key), (name, key)
