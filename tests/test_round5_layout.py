"""Round 5: theme contrast on the page's own tokens, for both themes.

Contrast uses the WCAG 2.x formula on the page's own theme tokens, for both themes.
"""
import re
from pathlib import Path

PAGE = (Path(__file__).resolve().parents[1] / 'src/meloshelf/presentation/web/index.html').read_text(encoding='utf-8')


def tokens(block: str) -> dict:
    found = re.findall(r'--([a-z0-9-]+):(#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{3}))(?![0-9a-fA-F])', block)
    # #abc means #aabbcc
    return {name: ('#' + ''.join(c * 2 for c in value[1:]) if len(value) == 4 else value) for name, value in found}


def theme_tokens():
    light = tokens(re.search(r'^:root\{([^}]*)\}', PAGE, re.M).group(1))
    dark = tokens(re.search(r':root\[data-theme="dark"\]\{([^}]*)\}', PAGE).group(1))
    return {'light': light, 'dark': dark}


def luminance(hex_color: str) -> float:
    channels = [int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast(a: str, b: str) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


# ── themes ──────────────────────────────────────────────────────────────────────

def test_dark_theme_tokens_match_between_the_system_and_the_explicit_selector():
    system = re.search(r'prefers-color-scheme:dark\)\{\s*:root:not\(\[data-theme="light"\]\)\{([^}]*)\}', PAGE).group(1)
    assert tokens(system) == theme_tokens()['dark']


def test_text_colours_meet_the_normal_text_contrast_in_both_themes():
    for name, t in theme_tokens().items():
        for text, surface in (('text', 'bg'), ('text', 'surface'), ('text-2', 'bg'), ('text-2', 'surface'),
                              ('text-2', 'surface-2'), ('accent', 'bg'), ('accent', 'surface'), ('success', 'surface'),
                              ('success', 'success-soft'), ('danger', 'danger-soft'), ('warn', 'warn-soft'),
                              ('accent', 'accent-soft'), ('text-3', 'bg'), ('text-3', 'surface'),
                              ('text-3', 'surface-2'), ('text-3', 'surface-3'), ('text-3', 'accent-soft')):
            ratio = contrast(t[text], t[surface])
            assert ratio >= 4.5, f'{name}: {text} on {surface} is {ratio:.2f}:1'


def test_the_text_on_accent_fills_meets_the_contrast_in_both_themes():
    for name, t in theme_tokens().items():
        assert contrast(t['accent-ink'], t['accent']) >= 4.5, f'{name}: accent-ink/accent is {contrast(t["accent-ink"], t["accent"]):.2f}:1'


def test_borders_and_focus_indicators_are_visible_against_their_surfaces():
    for name, t in theme_tokens().items():
        assert contrast(t['accent'], t['bg']) >= 3.0, name
    assert re.search(r':focus-visible\{[^}]*outline', PAGE), 'a visible keyboard focus indicator is defined'
