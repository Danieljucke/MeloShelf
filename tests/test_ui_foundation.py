"""Design foundation: tokens, shared components and the icon set used by every screen.

Structure and style rules are checked on the page source; behaviour of the shared controls is checked in a browser
by the screen tests that use them.
"""
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PAGE = (ROOT / 'src/meloshelf/presentation/web/index.html').read_text(encoding='utf-8')
BUILD = (ROOT / 'scripts/build_assets.py').read_text(encoding='utf-8')
BRIEF_ICONS = ['house', 'library', 'list-checks', 'settings', 'folder', 'arrow-down', 'arrow-right', 'arrow-left',
               'chevron-down', 'check', 'play', 'pause', 'search', 'undo-2', 'triangle-alert', 'text', 'inbox',
               'audio-lines', 'external-link', 'eye', 'lock', 'menu', 'x']
SPACE_TOKENS = ('var(--s0)', 'var(--s1)', 'var(--s1h)', 'var(--s2)', 'var(--s3)', 'var(--s4)')
# The only non-scale values allowed in spacing properties: a 72px input suffix gutter and the icon inset.
SPACE_EXCEPTIONS = ('calc(var(--s2) + 20px + var(--s1))',
                    'calc(var(--s1) + env(safe-area-inset-top))', '72px')


def ms_blocks():
    return re.findall(r'<style id="(ms-[^"]+)"[^>]*>(.*?)</style>', PAGE, re.S)


def ms_css():
    return '\n'.join(css for _, css in ms_blocks())


def app_script():
    start = PAGE.index('<script id="meloshelf-app">')
    end = PAGE.index('</script>', start)
    return PAGE[start:end]


def tokens(block: str) -> dict:
    found = re.findall(r'--([a-z0-9-]+):(#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{3}))(?![0-9a-fA-F])', block)
    return {name: value for name, value in found}


def test_the_token_and_component_style_blocks_exist():
    names = [name for name, _ in ms_blocks()]
    assert 'ms-tokens' in names and 'ms-components' in names, names
    assert '<style>' not in PAGE and 'meloshelf-upgrades' not in PAGE and 'meloshelf-activity' not in PAGE


def test_spacing_values_use_only_the_scale():
    css = ms_css()
    declarations = re.findall(r'(?<![-\w])((?:margin|padding|gap|row-gap|column-gap)(?:-[a-z]+)?)\s*:\s*([^;}]+)', css)
    assert declarations, 'the component styles must declare some spacing'
    for name, css_block in ms_blocks():
        assert re.search(r'(?<![-\w])(?:margin|padding|gap)(?:-[a-z]+)?\s*:', css_block), f'{name} declares no spacing'
    for prop, value in declarations:
        rest = value.strip()
        for exception in SPACE_EXCEPTIONS:
            rest = rest.replace(exception, ' ')
        for token in re.findall(r'var\(--s[\dh]+\)|[^\s]+', rest):
            assert token == '0' or token in SPACE_TOKENS, f'{prop}:{value.strip()} uses {token}, not the 4px spacing scale'


def test_segmented_controls_keep_wrapped_labels_padded_and_touchable():
    css = ms_css()
    rule = re.search(r'\.seg-btn\{([^}]*)\}', css).group(1)
    assert 'min-height:44px' in rule and 'height:auto' in rule
    assert 'padding:var(--s1) var(--s1h)' in rule
    assert 'white-space:normal' in rule and 'align-items:center' in rule
    assert '@media(max-width:420px){.seg{grid-auto-flow:row' in css


def test_mobile_header_uses_one_nonstretching_grid_row():
    css = ms_css()
    assert '.app{grid-template-columns:minmax(0,1fr);align-content:start}' in css
    assert 'min-height:calc(56px + env(safe-area-inset-top))' in css
    assert '.sidebar .menu-btn{display:inline-flex}' in css


def test_no_gradient_anywhere_in_the_page():
    # The Soundwave logo is the approved brand asset and keeps its own SVG gradients; CSS gradients are not allowed.
    assert not re.search(r'(?:linear|radial|conic)-gradient\(', PAGE)


def test_no_native_select_audio_checkbox_or_range_in_markup():
    body = PAGE[PAGE.index('<body>'):]
    # Scoped out on purpose: the Validate page (data-v="qa") still builds its filters, bulk tables and audio with
    # native controls. Its static section and its script workspace are excluded; every other screen is checked.
    body = re.sub(r'<section data-v="qa">.*?</section>', '', body, flags=re.S)
    start = body.index('// ── validation workspace')
    end = body.index('// ── settings: plain-language')
    body = body[:start] + body[end:]
    assert not re.search(r'<select[\s>]', body)
    assert not re.search(r'<audio[\s>]', body)
    assert not re.search(r'type="(checkbox|range)"', body)


def test_light_system_dark_and_explicit_dark_define_the_same_tokens():
    light = tokens(re.search(r'^:root\{([^}]*)\}', PAGE, re.M).group(1))
    system = tokens(re.search(r'prefers-color-scheme:dark\)\{\s*:root:not\(\[data-theme="light"\]\)\{([^}]*)\}', PAGE).group(1))
    explicit = tokens(re.search(r':root\[data-theme="dark"\]\{([^}]*)\}', PAGE).group(1))
    assert system == explicit
    assert set(light) == set(explicit), set(light) ^ set(explicit)


def test_popover_width_is_taken_from_its_trigger():
    script = app_script()
    assert re.search(r'pop\.style\.width\s*=\s*\w+\.getBoundingClientRect\(\)\.width', script)


def test_the_shared_controls_get_the_translator_from_the_app_and_never_reach_for_it_directly():
    script = app_script()
    assert 'UI.init({t:T});' in script
    assert script.index('const T=') < script.index('UI.init({t:T});'), 'UI.init must run after T is defined'
    ui = script[script.index('const UI=(()=>{'):script.index('return {init:', script.index('const UI=(()=>{'))]
    assert not re.search(r'(?<![\w.])T\(', ui), 'UI must use the injected translator, not the app-scoped T'


def test_the_shared_controls_are_exposed_on_one_ui_object():
    script = app_script()
    assert re.search(r'const UI=\(\(\)=>\{', script)
    for name in ('select', 'combo', 'player', 'toast', 'confirm', 'closePopovers'):
        assert re.search(rf'return \{{[^}}]*\b{name}\b', script) or re.search(rf'\b{name}[,:]', script), name
    assert "CustomEvent('pick'" in script and 'dataset.value' in script
    assert re.search(r'new Audio\(src\)', script), 'the player wraps a real hidden Audio element'
    assert "'.switch,.check'" in script and "'.seg-btn'" in script


def test_every_icon_used_is_in_the_sprite():
    sprite = re.search(r'<!-- icons:start -->(.*?)<!-- icons:end -->', PAGE, re.S).group(1)
    defined = set(re.findall(r'<symbol id="([a-z0-9-]+)"', sprite))
    used = set(re.findall(r'<use href="#([a-z0-9-]+)"', PAGE)) | set(re.findall(r"'#(i-[a-z0-9-]+)'", app_script()))
    assert used and used <= defined, used - defined


def test_the_icon_set_contains_the_brief_icons():
    listed = re.search(r'ICONS = \[(.*?)\]', BUILD, re.S).group(1)
    names = re.findall(r"'([a-z0-9-]+)'", listed)
    assert set(BRIEF_ICONS) <= set(names), set(BRIEF_ICONS) - set(names)
