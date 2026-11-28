"""Remembered folders: the first-run defaults, and the pair a successful preview stores."""
from pathlib import Path

from meloshelf.application.organize_api import default_folders

from test_organize_api import app, call  # noqa: F401  (fixture and helper)
from test_organize_service import library  # noqa: F401  (fixture used by the app fixture)


def _inside(child: str, parent: str) -> bool:
    child, parent = Path(child).resolve(), Path(parent).resolve()
    return child != parent and parent in child.parents


def test_defaults_with_a_music_folder(tmp_path):
    (tmp_path / 'Music').mkdir()
    source, dest = default_folders(tmp_path)
    assert source == str(tmp_path / 'Music')
    assert dest == str(tmp_path / 'Organized music')
    assert not _inside(dest, source) and not _inside(source, dest)


def test_defaults_without_a_music_folder_leave_the_source_empty_and_never_nest(tmp_path):
    source, dest = default_folders(tmp_path)
    assert source == ''
    assert not _inside(dest, str(tmp_path / 'Music'))
    assert dest == str(tmp_path / 'Organized music')


def test_a_successful_preview_is_remembered(app):
    status, before = call(app, 'GET', '/api/organize/folders')
    assert status == 200 and before['remembered'] is False

    status, body = call(app, 'POST', '/api/organize/preview',
                        {'source': str(app['source']), 'dest': str(app['dest'])})
    assert status == 200 and body['ok'] is True, body

    status, after = call(app, 'GET', '/api/organize/folders')
    assert status == 200
    assert after == {'source': str(app['source']), 'dest': str(app['dest']), 'remembered': True}


def test_a_refused_preview_is_not_remembered(app):
    refused = app['source'] / 'Organized'
    status, body = call(app, 'POST', '/api/organize/preview',
                        {'source': str(app['source']), 'dest': str(refused)})
    assert status == 400 and body['code'] == 'destination_inside_source'

    status, folders = call(app, 'GET', '/api/organize/folders')
    assert status == 200
    assert folders['remembered'] is False
    assert folders['dest'] != str(refused)
