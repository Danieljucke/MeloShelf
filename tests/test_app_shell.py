"""App shell and navigation: four destinations, a compact menu on small screens, the waiting badge, and no leftovers
from the removed screens. Structure and rules are checked on the page source; behaviour is checked in a browser."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGE = (ROOT / 'src/meloshelf/presentation/web/index.html').read_text(encoding='utf-8')
REMOVED_VIEWS = ('genres', 'identify', 'review', 'safety', 'albums', 'songs', 'artists')


def app_script():
    start = PAGE.index('<script id="meloshelf-app">')
    return PAGE[start:PAGE.index('</script>', start)]


def nav_html():
    return re.search(r'<nav[^>]*id="mainNav"[^>]*>(.*?)</nav>', PAGE, re.S).group(1)


def screens_css():
    return re.search(r'<style id="ms-screens">(.*?)</style>', PAGE, re.S).group(1)


def test_the_screens_style_block_exists_for_the_shell_and_screen_rules():
    assert '<style id="ms-screens">' in PAGE
    assert '.sidebar{' in screens_css() and '.nav-item{' in screens_css()


def test_nav_has_exactly_four_destinations_in_order():
    items = re.findall(r'<a class="nav-item" href="#([a-z]+)"', nav_html())
    assert items == ['home', 'library', 'needs', 'settings'], items
    assert nav_html().count('class="nav-item"') == 4


def test_each_destination_has_a_decorative_icon_and_a_translated_label():
    for anchor in re.findall(r'<a class="nav-item"[^>]*>.*?</a>', nav_html(), re.S):
        assert '<svg' in anchor and 'aria-hidden="true"' in anchor
        assert re.search(r'<span class="nav-label" data-i18n="nav\.[a-z]+">', anchor), anchor


def test_needs_review_carries_the_waiting_count_and_the_others_do_not():
    needs = re.search(r'<a class="nav-item" href="#needs".*?</a>', nav_html(), re.S).group(0)
    assert 'id="navBadge"' in needs
    assert nav_html().count('id="navBadge"') == 1


def test_the_menu_button_controls_the_nav_and_carries_the_menu_badge():
    button = re.search(r'<button[^>]*id="menuBtn"[^>]*>.*?</button>', PAGE, re.S).group(0)
    assert 'aria-controls="mainNav"' in button and 'aria-expanded="false"' in button
    assert 'aria-haspopup="true"' in button and 'aria-label="' in button
    assert 'id="menuBadge"' in button


def test_the_menu_button_is_hidden_above_600px_and_the_nav_is_a_popover_below_it():
    css = screens_css()
    wide, tight = css.split('@media (max-width:600px)', 1)
    assert '.sidebar .menu-btn{display:none' in wide or '.menu-btn{display:none' in wide
    assert '.sidebar .menu-btn{display:inline-flex}' in tight
    assert '.sidebar.menu-open .nav{display:flex}' in tight
    assert 'width:240px' in tight and 'right:var(--s2)' in tight


def test_the_sidebar_is_a_labelled_landmark_and_the_brand_is_present():
    assert re.search(r'<aside class="sidebar"', PAGE)
    assert 'class="brand"' in PAGE and 'MeloShelf' in PAGE.split('class="brand"', 1)[1][:300]


def test_the_sidebar_foot_is_present_in_wide_layouts():
    assert 'class="sidebar-foot"' in PAGE


def test_removed_views_and_their_links_are_gone():
    for view in REMOVED_VIEWS:
        assert f'data-v="{view}"' not in PAGE, view
        assert f'href="#{view}"' not in PAGE, view
    assert 'class="adv-nav"' not in PAGE and 'Advanced' not in nav_html()


def test_validate_stays_in_the_page_but_is_reachable_only_by_its_hash():
    assert 'data-v="qa"' in PAGE
    assert 'href="#qa"' not in PAGE and 'href="#qa"' not in nav_html()


def test_the_retained_views_are_the_only_views_the_router_knows():
    assert "const V=['home','library','needs','artist','settings','qa'];" in app_script()


def test_the_top_bar_scan_dialog_job_panels_and_collapse_control_are_removed():
    for marker in ('class="top"', 'id="activity"', 'id="scanDialog"', 'id="detailDialog"', 'id="heroScan"',
                   'id="langBtn"', 'id="themeBtn"', 'id="scanLaunch"', 'id="navToggle"', 'nav-collapsed',
                   'meloshelf.nav', 'id="mode-pill"'):
        assert marker not in PAGE, marker


def test_the_old_app_toast_element_is_gone_and_the_shared_toast_is_used():
    assert 'id="toast"' not in PAGE
    script = app_script()
    assert "$('toast')" not in script and "getElementById('toast')" not in script
    assert 'UI.toast(' in script or 'UI.toast' in script


def test_the_removed_controls_are_not_referenced_by_the_script():
    script = app_script()
    for name in ('navToggle', 'scanDialog', 'detailDialog', 'activity', 'themeBtn', 'langBtn', 'langMenu', 'themeMenu',
                 'scanLaunch', 'heroScan', 'mode-pill', 'source-path'):
        assert f"'{name}'" not in script, name


def test_set_badge_updates_the_nav_and_menu_badges_and_hides_them_at_zero():
    script = app_script()
    body = script[script.index('function setBadge(n)'):]
    body = body[:body.index('\n  }')]
    assert "'navBadge'" in body and "'menuBadge'" in body
    assert 'hidden=!n' in body or 'hidden = !n' in body
    assert "api('/api/organize/review')" in script and 'counts.waiting' in script


def test_the_badge_is_read_when_the_app_starts():
    script = app_script()
    start = script[script.rindex("(async()=>{"):]
    assert 'setBadge' in start[:600]


def test_show_is_the_single_entry_point_for_a_view_and_closes_the_tight_menu():
    script = app_script()
    assert 'function show(view' in script
    body = script[script.index('function show(view'):]
    body = body[:body.index('\n  }')]
    assert "classList.remove('menu-open')" in body or "setMenu(false)" in body
    assert "'menu-open'" in script and "e.key==='Escape'" in script


def test_the_tight_menu_script_is_wired_to_the_menu_button_and_the_nav():
    script = app_script()
    assert "$('#menuBtn')" in script or "$('menuBtn')" in script or "querySelector('#menuBtn')" in script
    assert "closest('#mainNav')" in script
    for key in ('Escape', 'ArrowDown', 'ArrowUp', 'Tab'):
        assert f"'{key}'" in script, key


def test_the_retained_hash_routes_are_still_read_from_the_location():
    script = app_script()
    assert "addEventListener('hashchange'" in script
    assert "h.startsWith('artist/')" in script


def test_choosing_a_destination_closes_the_tight_menu_even_when_it_is_already_open_and_returns_focus():
    script = app_script()
    start = script.index("querySelectorAll('#mainNav .nav-item')")
    block = script[start:start + 200]
    assert 'setMenu(false)' in block and 'menuBtn.focus()' in block


def test_the_tight_menu_also_closes_on_resize():
    assert "addEventListener('resize',()=>setMenu(false))" in app_script()


def test_demo_mode_answers_only_the_requests_a_remaining_screen_makes():
    script = app_script()
    assert "case '/api/config'" in script
    for removed in ('/api/activity', '/api/artists', '/api/albums', '/api/tracks', '/api/matches'):
        assert f"case '{removed}'" not in script, removed
    assert 'demo-data' not in PAGE and '<!--DEMO-DATA-->' not in PAGE
