"""Artwork caches, provenance and image safety.

* Every provider image carries its provenance (provider, entity, source page, author, licence, retrieval time, identity state) and
  the rights apart from the identity: a confirmed photograph is still display-only for rights purposes.
* Files are written atomically; a failed write leaves nothing under a real name; a crash's temporary file is cleaned up later.
* Cache identities are stable: two releases never share an image, a release and a group with one ID are different entries, a
  missing answer is asked again after a month, a busy answer is never stored.
* Remote images are only fetched over https from approved hosts, are checked by their bytes and by the size they declare.
Synthetic data only.
"""
import json
import os
import struct
import time
import urllib.error
from email.message import Message

import pytest

from meloshelf.application.album_covers import AlbumCoverService
from meloshelf.application.artist_photos import ArtistPhotoService
from meloshelf.domain.artist_identity import ArtistCandidate, decide_link
from meloshelf.domain.artwork import image_dimensions, sniff_image
from meloshelf.domain.models import Track
from meloshelf.infrastructure import atomic_file
from meloshelf.infrastructure.art_sources import SourceError, download_image, image_url_allowed
from meloshelf.infrastructure.artist_identity_store import ArtistLinks
from meloshelf.infrastructure.artwork import MISSING_LIFE, ArtworkCache
from meloshelf.infrastructure.database import Database
from meloshelf.infrastructure.repository import LibraryRepository

MB = 'cc2c9c3c-b7bc-4b8b-84d8-4fbd8779e493'
R1 = '11111111-1111-4111-8111-111111111111'
R2 = '22222222-2222-4222-8222-222222222222'
JPEG = b'\xff\xd8\xff\xe0' + b'J' * 600
PNG = b'\x89PNG\r\n\x1a\n' + b'P' * 600


def png_of(width, height):
    return b'\x89PNG\r\n\x1a\n' + struct.pack('>I', 13) + b'IHDR' + struct.pack('>II', width, height) + b'\x08\x02\x00\x00\x00'


class Wiki:
    def find(self, mb_id):
        return {'status': 'found', 'file': 'Kygo_2016.jpg', 'license': 'CC BY-SA 4.0', 'author': 'A. Photographer',
                'source_url': 'https://commons.wikimedia.org/wiki/File:Kygo_2016.jpg', 'thumb_url': 'https://upload.wikimedia.org/x.jpg'}

    def download(self, url):
        return 'image/jpeg', JPEG


class NoWiki:
    def find(self, mb_id):
        return {'status': 'none', 'reason': 'no image'}


class Fanart:
    name = 'fanart.tv'

    def artist_thumb(self, mb_id):
        return {'provider': self.name, 'url': 'https://assets.fanart.tv/fanart/k.jpg', 'source_url': 'https://fanart.tv/artist/' + mb_id,
                'license': 'fanart.tv community artwork: personal, non-commercial use', 'author': 'fanart.tv community',
                'terms_url': 'https://fanart.tv/api-docs/api-v3/', 'embeddable': False}

    def download(self, url):
        return 'image/png', PNG


@pytest.fixture
def db(tmp_path):
    database = Database(tmp_path / 'lib.sqlite3')
    database.initialize()
    LibraryRepository(database).save_many([Track('/k.mp3', 1, '.mp3', 1, 'T', 'Kygo', 'A', '', 'tagged')])
    ArtistLinks(database).record('Kygo', decide_link('Kygo', [ArtistCandidate(MB, 'Kygo', 100)]), looked_up_at=1.0)
    return database


# ── provenance and rights ────────────────────────────────────────────────────

def test_a_commons_photograph_carries_its_full_provenance_and_is_display_only(db, tmp_path):
    svc = ArtistPhotoService(db, tmp_path / 'p', Wiki(), clock=lambda: 1234.5)
    svc.ensure(MB)
    info = svc.info(MB)
    assert (info['provenance'], info['license'], info['author']) == ('wikimedia', 'CC BY-SA 4.0', 'A. Photographer')
    assert info['source_url'].startswith('https://commons.wikimedia.org/wiki/File:') and info['retrieved_at'] == 1234.5
    assert info['provider_entity'] == {'artist': MB, 'image': 'Kygo_2016.jpg'} and info['state'] == 'confirmed'
    assert info['rights']['display'] is True and info['rights']['embed'] is False
    assert info['usage'] == {'display': 'confirmed', 'embed': 'restricted'}


def test_a_fanart_photograph_is_confirmed_as_to_identity_and_restricted_as_to_embedding(db, tmp_path):
    svc = ArtistPhotoService(db, tmp_path / 'p', NoWiki(), extras=[Fanart()])
    svc.ensure(MB)
    info = svc.info(MB)
    assert info['provenance'] == 'fanart.tv' and info['source_url'] == 'https://fanart.tv/artist/' + MB
    assert info['provider_entity']['image'] == 'https://assets.fanart.tv/fanart/k.jpg'
    assert info['usage'] == {'display': 'confirmed', 'embed': 'restricted'} and 'personal' in info['rights']['basis']


def test_a_persons_own_photograph_keeps_its_source_and_is_never_embedded(db, tmp_path):
    svc = ArtistPhotoService(db, tmp_path / 'p', Wiki())
    svc.set_manual(MB, 'image/jpeg', JPEG, note='from my own collection')
    info = svc.info(MB)
    assert info['provenance'] == 'user' and info['note'] == 'from my own collection' and info['rights']['embed'] is False


def test_changing_the_source_keeps_the_attribution_of_each_image(db, tmp_path):
    svc = ArtistPhotoService(db, tmp_path / 'p', Wiki())
    svc.ensure(MB)
    svc.reject_image(MB)
    again = ArtistPhotoService(db, tmp_path / 'p', NoWiki(), extras=[Fanart()])
    again.ensure(MB)
    assert again.info(MB)['provenance'] == 'fanart.tv' and again.info(MB)['author'] == 'fanart.tv community'
    assert again.rejections(MB)[0]['provider'] == 'wikimedia'                    # the history still says where the first one came from


def test_the_summaries_for_the_artists_page_carry_the_same_provenance(db, tmp_path):
    svc = ArtistPhotoService(db, tmp_path / 'p', Wiki())
    svc.ensure(MB)
    summary = svc.summaries([MB])[MB]
    assert summary['usage']['embed'] == 'restricted' and summary['retrieved_at'] and summary['provider_entity']['artist'] == MB


def test_nothing_the_page_receives_names_a_folder_or_a_key(db, tmp_path):
    svc = ArtistPhotoService(db, tmp_path / 'secret-folder', Wiki())
    svc.ensure(MB)
    text = json.dumps([svc.info(MB), svc.summaries([MB])])
    assert 'secret-folder' not in text and str(tmp_path) not in text and 'file_key' not in text


# ── atomic writes ────────────────────────────────────────────────────────────

def test_a_failed_move_leaves_neither_the_image_nor_a_temporary_file(db, tmp_path, monkeypatch):
    svc = ArtistPhotoService(db, tmp_path / 'p', Wiki())
    monkeypatch.setattr(os, 'replace', lambda *a, **k: (_ for _ in ()).throw(OSError('disk full')))
    with pytest.raises(OSError):
        svc._store(JPEG, 'image/jpeg')
    assert list((tmp_path / 'p').iterdir()) == []


def test_identical_bytes_are_stored_once(db, tmp_path):
    svc = ArtistPhotoService(db, tmp_path / 'p', Wiki())
    first, second = svc._store(JPEG, 'image/jpeg'), svc._store(JPEG, 'image/jpeg')
    assert first == second and len(list((tmp_path / 'p').iterdir())) == 1


def test_a_temporary_file_left_by_a_crash_is_removed_later_but_a_fresh_one_is_not(tmp_path):
    folder = tmp_path / 'covers'
    folder.mkdir()
    old, fresh = folder / '.part-old.tmp', folder / '.part-new.tmp'
    old.write_bytes(b'x')
    fresh.write_bytes(b'x')
    os.utime(old, (time.time() - 7200, time.time() - 7200))
    assert atomic_file.clean_partials(folder) == 1
    assert not old.exists() and fresh.exists()


def test_a_write_replaces_an_existing_file_in_one_step(tmp_path):
    target = tmp_path / 'a.jpg'
    atomic_file.write_atomic(target, JPEG)
    atomic_file.write_atomic(target, PNG)
    assert target.read_bytes() == PNG and [p.name for p in tmp_path.iterdir()] == ['a.jpg']


# ── cache identities ─────────────────────────────────────────────────────────

@pytest.fixture
def cover_cache(db, tmp_path):
    calls, now = [], [1_000_000.0]

    def fetch_by_kind(url):
        calls.append(url)
        if R2 in url:
            return 'missing', '', b''
        return 'image', 'image/jpeg', JPEG

    cache = ArtworkCache(db, tmp_path / 'art', fetch=fetch_by_kind, clock=lambda: now[0])
    return cache, calls, now


def test_two_releases_never_share_an_image_entry(cover_cache):
    cache, calls, _ = cover_cache
    assert cache.cover(R1)[1] == JPEG
    assert cache.cover(R2) is None
    assert len(calls) == 2 and R1 in calls[0] and R2 in calls[1]


def test_a_release_and_a_release_group_with_one_id_are_different_entries(cover_cache):
    cache, calls, _ = cover_cache
    cache.cover(R1)
    cache.cover(R1, group=True)
    assert len(calls) == 2 and 'release-group' in calls[1] and ArtworkCache._key(R1) != ArtworkCache._key(R1, True)


def test_a_cover_is_requested_once_and_survives_a_restart(db, tmp_path, cover_cache):
    cache, calls, _ = cover_cache
    cache.cover(R1)
    reopened = ArtworkCache(Database(db.path), tmp_path / 'art', fetch=lambda url: (_ for _ in ()).throw(AssertionError('asked again')))
    assert reopened.cover(R1)[1] == JPEG and len(calls) == 1


def test_a_missing_answer_is_remembered_for_a_month_then_asked_again(cover_cache):
    cache, calls, now = cover_cache
    assert cache.cover(R2) is None and cache.cover(R2) is None and len(calls) == 1
    now[0] += MISSING_LIFE + 1
    assert cache.cover(R2) is None and len(calls) == 2


def test_a_busy_or_failed_answer_is_not_stored_as_missing(db, tmp_path):
    answers = [OSError('Cover Art Archive answered HTTP 503'), ('image', 'image/jpeg', JPEG)]

    def fetch(url):
        outcome = answers.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    cache = ArtworkCache(db, tmp_path / 'art', fetch=fetch)
    assert cache.cover(R1) is None
    assert cache.cover(R1)[1] == JPEG


def test_a_cover_whose_bytes_do_not_match_its_declared_type_or_size_is_refused(db, tmp_path):
    cache = ArtworkCache(db, tmp_path / 'art', fetch=lambda url: ('image', 'image/png', JPEG))
    assert cache.cover(R1) is None
    big = ArtworkCache(db, tmp_path / 'art2', fetch=lambda url: ('image', 'image/png', png_of(30000, 30000)))
    assert big.cover(R2) is None
    assert not list((tmp_path / 'art').glob('*')) and not list((tmp_path / 'art2').glob('*'))


def test_a_manual_cover_is_content_addressed_and_never_overwritten_by_the_catalogue(db, tmp_path):
    cache = ArtworkCache(db, tmp_path / 'art', fetch=lambda url: ('image', 'image/jpeg', JPEG))
    svc = AlbumCoverService(db, cache, tmp_path / 'covers')
    svc.set_manual('Album', 'Artist', 'image/png', PNG)
    assert svc.cover('Album', 'Artist')[1] == PNG
    svc.set_manual('Album', 'Artist', 'image/png', PNG)
    assert len(list((tmp_path / 'covers').iterdir())) == 1


# ── image safety ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize('url', [
    'http://assets.fanart.tv/fanart/a.jpg',                        # not https
    'https://assets.fanart.tv@evil.example/a.jpg',                 # a host hidden after user info
    'https://assets.fanart.tv.evil.example/a.jpg',                 # a look-alike host
    'https://evil.example/https://assets.fanart.tv/a.jpg',
    'https://127.0.0.1/a.jpg', 'https://localhost/a.jpg', 'https://[::1]/a.jpg', 'https://169.254.169.254/latest/meta-data',
    'file:///C:/Windows/win.ini', 'ftp://assets.fanart.tv/a.jpg', '//assets.fanart.tv/a.jpg', '', None, 42])
def test_only_approved_https_hosts_are_ever_fetched(url):
    assert image_url_allowed('fanart.tv', url) is False
    with pytest.raises(SourceError):
        download_image('fanart.tv', url, lambda u: (_ for _ in ()).throw(AssertionError('fetched')))


def test_an_unknown_provider_has_no_approved_host():
    assert image_url_allowed('somewhere', 'https://assets.fanart.tv/a.jpg') is False


def test_the_real_type_and_size_decide_not_the_declared_ones():
    assert download_image('fanart.tv', 'https://assets.fanart.tv/a.jpg', lambda u: ('text/html', JPEG))[0] == 'image/jpeg'
    with pytest.raises(SourceError):
        download_image('fanart.tv', 'https://assets.fanart.tv/a.jpg', lambda u: ('image/jpeg', b'<html>not an image</html>'))
    with pytest.raises(SourceError):
        download_image('fanart.tv', 'https://assets.fanart.tv/a.jpg', lambda u: ('image/jpeg', JPEG + b'x' * 3_000_000))
    with pytest.raises(SourceError):
        download_image('fanart.tv', 'https://assets.fanart.tv/a.jpg', lambda u: ('image/png', png_of(40000, 40000)))


def test_dimensions_are_read_from_the_header_without_decoding():
    assert image_dimensions(png_of(640, 480)) == (640, 480)
    assert image_dimensions(JPEG) is None
    assert sniff_image(png_of(640, 480)) == 'image/png' and sniff_image(png_of(20000, 100)) is None
    assert sniff_image(png_of(12000, 12000)) is None and sniff_image(png_of(4000, 4000)) == 'image/png'


def test_a_provider_photograph_with_absurd_dimensions_is_refused_and_remembered(db, tmp_path):
    class Bomb(Wiki):
        def download(self, url):
            return 'image/png', png_of(60000, 60000)

    svc = ArtistPhotoService(db, tmp_path / 'p', Bomb())
    assert svc.ensure(MB)['status'] == 'rejected_image' and svc.image(MB) is None


def test_the_page_cannot_make_the_application_fetch_an_address(db, tmp_path):
    class Spy(Wiki):
        def __init__(self):
            self.found = []

        def find(self, mb_id):
            self.found.append(mb_id)
            return super().find(mb_id)

    spy = Spy()
    svc = ArtistPhotoService(db, tmp_path / 'p', spy)
    svc.ensure(MB, verified_ids={MB})
    assert spy.found == [MB]
    with pytest.raises(Exception):
        svc.ensure('http://169.254.169.254/latest/meta-data')


def test_provider_text_is_reduced_to_plain_text():
    from meloshelf.infrastructure.wikimedia import WikimediaPhotoProvider
    answers = iter([
        {'relations': [{'type': 'wikidata', 'url': {'resource': 'https://www.wikidata.org/wiki/Q123'}}]},
        {'entities': {'Q123': {'claims': {'P18': [{'mainsnak': {'datavalue': {'value': 'Kygo.jpg'}}}]}}}},
        {'query': {'pages': [{'imageinfo': [{'thumburl': 'https://upload.wikimedia.org/t.jpg', 'descriptionurl': 'https://commons.wikimedia.org/wiki/File:Kygo.jpg', 'mime': 'image/jpeg',
                                             'extmetadata': {'LicenseShortName': {'value': '<b>CC BY</b> 4.0'},
                                                             'Artist': {'value': '<a href="javascript:alert(1)">Jane</a> <script>x()</script>&amp; Co'}}}]}]}}])
    class Free:
        def wait(self, *a):
            pass
    found = WikimediaPhotoProvider('MeloShelf/test (contact@example.org)', json_get=lambda url: next(answers), mb_limiter=Free(),
                                   wiki_limiter=Free()).find(MB)
    assert '<' not in found['author'] and '>' not in found['author'] and 'javascript' not in found['author'].replace('alert(1)', '')
    assert found['license'] == 'CC BY 4.0' and found['author'].endswith('& Co')
