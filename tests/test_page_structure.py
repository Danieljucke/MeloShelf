"""The page's views must each contain their own content: a view that closes early leaks cards into every other view."""
from html.parser import HTMLParser
from pathlib import Path

PAGE = Path(__file__).resolve().parents[1] / 'src' / 'meloshelf' / 'presentation' / 'web' / 'index.html'


class Placement(HTMLParser):
    """Records, for every element with a given class, which data-v view (if any) it sits in."""

    def __init__(self):
        super().__init__()
        self.stack, self.found = [], []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ('br', 'img', 'input', 'link', 'meta', 'hr', 'source'):
            view = next((v for t, v in reversed(self.stack) if v), '')
            if 'settings-card' in (a.get('class') or ''):
                self.found.append(view)
            return
        view = a.get('data-v') or ''
        self.stack.append((tag, view))
        if 'settings-card' in (a.get('class') or ''):
            self.found.append(next((v for t, v in reversed(self.stack) if v), ''))

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break


def test_every_settings_card_belongs_to_the_settings_view():
    body = PAGE.read_text(encoding='utf-8').split('<body>', 1)[1].split('<script id="meloshelf-app">', 1)[0]
    parser = Placement()
    parser.feed(body)
    assert parser.found and set(parser.found) == {'settings'}, parser.found


def test_the_page_no_longer_claims_originals_are_never_changed():
    page = PAGE.read_text(encoding='utf-8')
    assert 'ORIGINALS ARE NEVER CHANGED' not in page.upper()
