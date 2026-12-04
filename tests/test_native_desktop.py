import json
import sys
import threading
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from meloshelf.desktop import (Desktop, Instance, application_url, clamp_placement, external_allowed,
                               appearance, bootstrap_document, legacy_instance_busy, navigation_allowed, splash_markup)


@pytest.mark.parametrize('url', ['https://127.0.0.1:55/', 'http://localhost:55/', 'http://127.0.0.1.attacker:55/',
                               'http://user@127.0.0.1:55/', 'file:///C:/music', 'http://127.0.0.1:55/?token=x'])
def test_only_a_plain_loopback_application_origin_can_be_an_instance(url):
    assert not application_url(url)


def test_navigation_never_exposes_native_host_to_foreign_or_file_content():
    origin = 'http://127.0.0.1:53124/'
    assert navigation_allowed(origin+'#settings', origin)
    assert navigation_allowed(origin+'api/qa/export', origin)
    assert navigation_allowed('about:blank', origin)
    for url in ['http://127.0.0.1:53125/', 'https://github.com/', 'file:///C:/', 'javascript:alert(1)',
                'data:text/html,hello', 'http://attacker@127.0.0.1:53124/']:
        assert not navigation_allowed(url, origin)


def test_external_documentation_requires_https_and_exact_authorized_domain():
    assert external_allowed('https://musicbrainz.org/doc/MusicBrainz_Database')
    assert external_allowed('https://en.wikipedia.org/wiki/Artist')
    for url in ['http://musicbrainz.org/', 'https://musicbrainz.org.attacker/', 'https://musicbrainz.org@attacker/',
                'https://user:secret@musicbrainz.org/', 'https://musicbrainz.org:1234/', 'file:///C:/x']:
        assert not external_allowed(url)


def test_only_the_exact_host_splash_data_document_can_load_before_the_backend():
    html, url = bootstrap_document('light')
    assert 'window.__msSplashPainted=true' in html
    assert navigation_allowed(url, None, url)
    assert not navigation_allowed(url+'A', None, url)
    assert not navigation_allowed('data:text/html,<script>evil()</script>', None, url)


def test_saved_light_and_dark_preferences_control_the_first_native_frame(tmp_path):
    from meloshelf.infrastructure.database import Database
    from meloshelf.infrastructure.match_store import MatchStore
    db = Database(tmp_path/'library.sqlite3')
    db.initialize()
    for theme in ('light', 'dark'):
        MatchStore(db).set_setting('ui_theme', theme)
        assert appearance(db.path) == theme


def test_removed_monitor_and_oversized_window_return_to_visible_working_area():
    result = clamp_placement({'x':4000, 'y':100, 'width':2560, 'height':1440}, [(0, 0, 1366, 728)])
    assert result == {'x':0, 'y':0, 'width':1366, 'height':728, 'maximized':False}
    assert clamp_placement({}, [(0, 0, 1366, 728)])['height'] == 728


def test_negative_monitor_coordinates_are_preserved_and_maximize_does_not_lose_normal_bounds():
    original = {'x':-1600, 'y':80, 'width':1280, 'height':820, 'maximized':True}
    assert clamp_placement(original, [(0, 0, 1920, 1040), (-1920, 0, 1920, 1040)]) == original


def test_splash_uses_official_brand_and_independent_center_and_footer():
    for theme, background in [('light', '#f6f3f5'), ('dark', '#151115')]:
        splash = splash_markup(theme)
        assert 'place-items:center' in splash and 'position:absolute;bottom:' in splash
        assert 'by Mélo Technology' in splash and 'MeloShelf Soundwave' in splash and background in splash
        assert 'Clustriva' not in splash and 'setTimeout' not in splash


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows kernel instance events')
def test_kernel_instance_is_exclusive_focuses_and_recovers_after_stale_state(tmp_path):
    (tmp_path/'instance.json').write_text(json.dumps({'pid':999999,'url':'http://127.0.0.1:1/'}))
    primary = Instance(tmp_path)
    focused = threading.Event()
    try:
        assert primary.owner
        primary.listen(focused.set)
        other = Instance(tmp_path)
        try:
            assert not other.owner and focused.wait(2)
        finally:
            other.close()
    finally:
        primary.close()
    replacement = Instance(tmp_path)
    try:
        assert replacement.owner
    finally:
        replacement.close()


def test_close_does_not_abort_inflight_backup_or_restore(tmp_path):
    host = Desktop(tmp_path/'library.sqlite3', tmp_path)
    stopped = threading.Event()
    host.window = SimpleNamespace(create_confirmation_dialog=lambda *_:True,
                                  destroy=stopped.set, events=SimpleNamespace(closing=MockEvent()))
    host.panel = SimpleNamespace(waiting=Mock())
    worker = lambda: SimpleNamespace(cancel=Mock(), _thread=None)
    host.server = SimpleNamespace(jobs=SimpleNamespace(_threads={}, pause_all=Mock()),
                                  organizer=SimpleNamespace(_thread=None,pause=Mock()),
                                  health=SimpleNamespace(status=lambda:{'state':'idle'},control=Mock()),
                                  photo_batch=worker(), album_enrichment=worker(), fallback_jobs=worker())
    host.post_started()
    assert host.close_requested() is False
    assert not stopped.wait(.1), 'the file operation must settle before the window closes'
    host.post_finished()
    assert stopped.wait(2)


class MockEvent:
    def __isub__(self, handler):
        return self


def test_legacy_browser_host_cannot_start_a_second_backend_and_its_state_is_preserved(tmp_path):
    state = tmp_path/'instance.json'
    state.write_text(json.dumps({'url':'http://127.0.0.1:12345/','pid':123}))
    assert legacy_instance_busy(state, lambda _:True)
    assert not legacy_instance_busy(state, lambda _:False)
    host = Desktop(tmp_path/'library.sqlite3', tmp_path)
    host.shutdown()
    assert state.exists(), 'a failed new host must not erase the earlier running instance state'


def test_close_before_backend_initialization_never_starts_pending_restore(tmp_path):
    factory = Mock()
    host = Desktop(tmp_path/'library.sqlite3', tmp_path, server_factory=factory)
    host.host_ready = True
    host.closing = True
    host.begin()
    factory.assert_not_called()


def test_shutdown_rejects_new_work_before_waiting_for_existing_transactions(tmp_path):
    host = Desktop(tmp_path/'library.sqlite3', tmp_path)
    assert host.post_started() is True
    host.closing = True
    assert host.post_started() is False
    assert host.http_workers == 1
    host.post_finished()
    assert host.http_workers == 0


def test_missing_host_dependency_has_native_recovery_and_releases_instance(tmp_path, monkeypatch):
    from meloshelf import desktop, desktop_windows
    owner = SimpleNamespace(owner=True, close=Mock())
    recover = Mock(return_value=False)
    monkeypatch.setattr(desktop, 'Instance', lambda _:owner)
    monkeypatch.setattr(desktop, 'runtime_version', lambda:'1.0')
    monkeypatch.setattr(desktop_windows, 'run_window', Mock(side_effect=ImportError('host dependency')))
    monkeypatch.setattr(desktop_windows, 'runtime_recovery', recover)
    assert desktop.run_desktop(tmp_path/'library.sqlite3', tmp_path) == 5
    recover.assert_called_once()
    owner.close.assert_called_once()


@pytest.mark.parametrize('state', ['normal', 'maximized', 'minimized'])
def test_splash_frame_transition_preserves_normal_placement_and_window_state(monkeypatch, state):
    from meloshelf.desktop_windows import set_splash_frame
    styles = SimpleNamespace(Sizable='sizable', **{'None':'none'})
    states = SimpleNamespace(Normal='normal')
    monkeypatch.setitem(sys.modules, 'System.Windows.Forms', SimpleNamespace(FormBorderStyle=styles, FormWindowState=states))
    normal = (-1500, 80, 1280, 820)
    form = SimpleNamespace(FormBorderStyle='none', WindowState=state, Bounds=normal if state=='normal' else (-1920,0,1920,1040),
                           RestoreBounds=normal, frameless=True)
    window = SimpleNamespace(native=form, frameless=True)
    set_splash_frame(window, False)
    assert form.FormBorderStyle == 'sizable' and form.WindowState == state and form.Bounds == normal
    assert not window.frameless and not form.frameless
    assert form.ShowIcon
    set_splash_frame(window, True)
    assert form.FormBorderStyle == 'none' and form.WindowState == state and form.Bounds == normal
    assert window.frameless and form.frameless
    assert not form.ShowIcon


def test_only_usable_main_content_restores_window_controls(tmp_path):
    host = Desktop(tmp_path/'library.sqlite3', tmp_path)
    host.origin = 'http://127.0.0.1:53124/'
    restored = threading.Event()
    host.window = SimpleNamespace(get_current_url=lambda:host.origin, evaluate_js=lambda _: {'ready':True,'failed':False})
    host.panel = SimpleNamespace(show_main=restored.set, hide=Mock())
    host.loaded()
    assert restored.wait(2) and host.ready
    host.panel.hide.assert_not_called()


def test_initial_splash_paint_does_not_restore_title_bar_controls(tmp_path):
    host = Desktop(tmp_path/'library.sqlite3', tmp_path)
    painted = threading.Event()
    host.window = SimpleNamespace(get_current_url=lambda:'about:blank', evaluate_js=lambda _:True)
    host.panel = SimpleNamespace(hide=painted.set, show_main=Mock())
    host.loaded()
    assert painted.wait(2) and not host.ready
    host.panel.show_main.assert_not_called()
