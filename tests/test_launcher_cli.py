from meloshelf import launcher


def test_packaged_launcher_routes_explicit_headless_database(monkeypatch):
    seen = []
    from meloshelf import __main__
    monkeypatch.setattr(__main__, 'main', lambda argv: (seen.append(argv), 0)[1])
    args = ['--no-browser', '--db', 'disposable.sqlite3', '--port', '63421']
    assert launcher.main(args) == 0
    assert seen == [args]


def test_explicit_default_profile_shares_the_normal_desktop_instance(monkeypatch, tmp_path):
    from meloshelf import desktop
    monkeypatch.setattr(launcher.Path, 'home', lambda:tmp_path)
    monkeypatch.setattr(launcher, 'data_dir', lambda:tmp_path/'desktop-state')
    monkeypatch.setattr(launcher, '_prepare_streams', lambda _:None)
    seen = []
    monkeypatch.setattr(desktop, 'run_desktop', lambda db, folder, **kw:(seen.append((db,folder)),0)[1])
    assert launcher.main([]) == 0
    assert launcher.main(['--db', str(tmp_path/'.meloshelf'/'library.sqlite3')]) == 0
    assert seen[0] == seen[1]
