from meloshelf import launcher


def test_packaged_launcher_routes_explicit_headless_database(monkeypatch):
    seen = []
    from meloshelf import __main__
    monkeypatch.setattr(__main__, 'main', lambda argv: (seen.append(argv), 0)[1])
    args = ['--no-browser', '--db', 'disposable.sqlite3', '--port', '63421']
    assert launcher.main(args) == 0
    assert seen == [args]
