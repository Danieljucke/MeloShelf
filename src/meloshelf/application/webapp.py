"""Loopback-only GUI service. All operations are read-only with respect to audio."""
import json
import logging
import os
import re
import secrets
import sqlite3
from pathlib import Path
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

from meloshelf import __version__
from meloshelf.application.jobs import JobService
from meloshelf.application.recognition import RecognitionService
from meloshelf.domain.outcomes import describe
from meloshelf.infrastructure.database import Database, DatabaseBusyError
from meloshelf.infrastructure.repository import LibraryRepository
from meloshelf.infrastructure.match_store import MatchStore
from meloshelf.infrastructure.fingerprint import Fingerprinter, locate_fpcalc
from meloshelf.infrastructure.music_api import AcoustIDClient, MusicBrainzClient

log=logging.getLogger(__name__)

MAX_IDENTIFY_BATCH=100_000
TRACK_STATUSES=('tagged','review','unidentified')
# Sample data lives in one marked block of the page and is removed before serving,
# so the running application can only ever show data from the library database.
DEMO_BLOCK=re.compile(r'<!--DEMO-DATA-->.*?<!--/DEMO-DATA-->',re.S)


def acoustid_key():return os.environ.get('MELOSHELF_ACOUSTID_KEY','').strip()
def musicbrainz_agent():return os.environ.get('MELOSHELF_MUSICBRAINZ_USER_AGENT','').strip()


def default_recognition(database: Database, fingerprinter: Fingerprinter):
    """Build the recognition factory and preflight check used by identification jobs."""
    store=MatchStore(database)

    def factory(offline, should_cancel):
        acoustid=AcoustIDClient(acoustid_key(),should_cancel=should_cancel) if acoustid_key() and not offline else None
        musicbrainz=(MusicBrainzClient(musicbrainz_agent(),should_cancel=should_cancel)
                     if musicbrainz_agent() and not offline else None)
        return RecognitionService(fingerprinter,acoustid,musicbrainz,store,offline=offline)

    def preflight(offline):
        if not fingerprinter.available():return 'fpcalc_unavailable'
        if not offline and not acoustid_key():return 'acoustid_key_missing'
        return ''

    return factory,preflight


class MeloShelfServer(ThreadingHTTPServer):
    daemon_threads=True
    allow_reuse_address=True
    # The page fires several API calls at once; the default backlog of 5 makes
    # the surplus connections wait for a TCP retry.
    request_queue_size=128

    def __init__(self, address, db_path, html_path, *, fingerprinter=None, recognition_factory=None, preflight=None):
        super().__init__(address,ApiHandler)
        self.db_path=Path(db_path)
        self.html_path=Path(html_path)
        self.token=secrets.token_urlsafe(32)
        # Schema and WAL are settled here, before the first request can arrive.
        self.database=Database(self.db_path)
        self.database.initialize()
        self.repo=LibraryRepository(self.database)
        self.store=MatchStore(self.database)
        if fingerprinter is None:
            location=locate_fpcalc(configured=self.store.get_setting('fpcalc_path',''))
            self.fpcalc_location=location
            fingerprinter=Fingerprinter(executable=location.path or 'fpcalc')
        self.fingerprinter=fingerprinter
        factory,check=default_recognition(self.database,self.fingerprinter)
        self.jobs=JobService(self.database,recognition_factory=recognition_factory or factory,
                             preflight=preflight or check)


def handler_json(handler, status, data):
    raw=json.dumps(data,ensure_ascii=False).encode('utf-8')
    handler.send_response(status)
    handler.send_header('Content-Type','application/json; charset=utf-8')
    handler.send_header('Cache-Control','no-store')
    handler.send_header('X-Content-Type-Options','nosniff')
    handler.send_header('Content-Length',str(len(raw)))
    handler.end_headers();handler.wfile.write(raw)


class BadRequest(ValueError):
    pass


def _paging(query, default=60, maximum=300):
    try:
        limit=max(1,min(maximum,int(query.get('limit',[str(default)])[0])))
        offset=max(0,int(query.get('offset',['0'])[0]))
    except ValueError:
        raise BadRequest('Invalid paging') from None
    return limit,offset


def _text(query, name):return query.get(name,[''])[0][:200]


class ApiHandler(BaseHTTPRequestHandler):
    def log_message(self,fmt,*args):pass

    def _authorized_host(self):
        host=self.headers.get('Host','')
        port=self.server.server_address[1]
        return host in (f'127.0.0.1:{port}',f'localhost:{port}')

    def _read_json(self):
        try:
            size=int(self.headers.get('Content-Length','0'))
            if size<0 or size>32768:raise ValueError('Payload too large')
            return json.loads(self.rfile.read(size))
        except (ValueError,UnicodeDecodeError,json.JSONDecodeError):
            return None

    def _guarded(self,route):
        """Turn failures into a JSON answer instead of a dropped connection."""
        try:return route()
        except BadRequest as exc:return handler_json(self,400,{'error':str(exc)})
        except DatabaseBusyError as exc:
            log.warning('database busy method=%s path=%s detail=%s',self.command,self.path,exc)
            return handler_json(self,503,{'error':str(exc)})
        except sqlite3.Error as exc:
            log.exception('database error method=%s path=%s',self.command,self.path)
            return handler_json(self,500,{'error':f'Library database error: {type(exc).__name__}: {exc}'})

    def do_GET(self):return self._guarded(self._get)
    def do_POST(self):return self._guarded(self._post)

    # ── GET ──────────────────────────────────────────────────────────────────

    def _page(self):
        html=self.server.html_path.read_text(encoding='utf-8')
        raw=DEMO_BLOCK.sub('',html).replace('__MELOSHELF_TOKEN__',self.server.token).encode('utf-8')
        self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8');self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff');self.send_header('Content-Length',str(len(raw)))
        self.end_headers();self.wfile.write(raw)

    def _get(self):
        if not self._authorized_host():return handler_json(self,403,{'error':'Host not allowed'})
        parsed=urlparse(self.path);q=parse_qs(parsed.query);server=self.server
        route=parsed.path
        if route in ('/','/index.html'):return self._page()
        if route=='/api/status':return handler_json(self,200,server.jobs.status())
        if route=='/api/activity':return handler_json(self,200,server.jobs.activity())
        if route=='/api/config':
            return handler_json(self,200,{'mode':'local','read_only':True,'version':__version__,
              'database':str(server.db_path),
              'fpcalc_available':server.fingerprinter.available(),
              'acoustid_configured':bool(acoustid_key()),
              'musicbrainz_configured':bool(musicbrainz_agent()),
              'max_identify_batch':MAX_IDENTIFY_BATCH})
        if route=='/api/stats':return handler_json(self,200,server.repo.counts())
        if route=='/api/tracks':
            limit,offset=_paging(q,default=50,maximum=200)
            status=_text(q,'status')
            if status and status not in TRACK_STATUSES:raise BadRequest('Invalid status')
            search=_text(q,'q')
            return handler_json(self,200,{'tracks':server.repo.list_tracks(limit=limit,offset=offset,query=search,status=status),
                                          'total':server.repo.count_tracks(query=search,status=status),'offset':offset,'limit':limit})
        if route=='/api/artists':
            limit,offset=_paging(q)
            artists,total=server.repo.artists(limit=limit,offset=offset,query=_text(q,'q'))
            return handler_json(self,200,{'artists':artists,'total':total,'offset':offset,'limit':limit})
        if route=='/api/settings':
            return handler_json(self,200,server.store.automation_settings())
        if route=='/api/artist-identities':
            limit,offset=_paging(q)
            artists,total=server.repo.artist_identities(limit=limit,offset=offset,query=_text(q,'q'))
            return handler_json(self,200,{'artists':artists,'total':total,'offset':offset,'limit':limit})
        if route=='/api/albums':
            limit,offset=_paging(q)
            albums,total=server.repo.albums(limit=limit,offset=offset,query=_text(q,'q'),artist=_text(q,'artist'),sort=_text(q,'sort'))
            return handler_json(self,200,{'albums':albums,'total':total,'offset':offset,'limit':limit})
        if route=='/api/matches':
            limit,offset=_paging(q,default=50,maximum=200)
            return handler_json(self,200,{'matches':server.store.list_results(limit,offset),
                                          'total':server.store.count_results(),'offset':offset,'limit':limit})
        if route=='/api/jobs/errors':
            job_id=_text(q,'job_id');code=_text(q,'code')
            if not job_id:raise BadRequest('job_id is required')
            limit,offset=_paging(q,default=100,maximum=500)
            outcome=describe(code)
            return handler_json(self,200,{'items':server.jobs.error_items(job_id,code or None,limit=limit,offset=offset),
                                          'outcome':{'label':outcome.label,'hint':outcome.hint,'retryable':outcome.retryable}})
        return handler_json(self,404,{'error':'Not found'})

    # ── POST ─────────────────────────────────────────────────────────────────

    def _post(self):
        if not self._authorized_host():return handler_json(self,403,{'error':'Host not allowed'})
        origin=self.headers.get('Origin')
        if origin and origin not in (f'http://127.0.0.1:{self.server.server_address[1]}',f'http://localhost:{self.server.server_address[1]}'):
            return handler_json(self,403,{'error':'Origin not allowed'})
        if self.headers.get('X-MeloShelf-Token')!=self.server.token:
            return handler_json(self,403,{'error':'Invalid session token'})
        payload=self._read_json()
        if not isinstance(payload,dict):return handler_json(self,400,{'error':'Invalid JSON'})
        path=urlparse(self.path).path;jobs=self.server.jobs
        if path=='/api/scan':
            folder=payload.get('folder')
            if not isinstance(folder,str) or not folder.strip() or not Path(folder).expanduser().is_dir():
                return handler_json(self,400,{'error':'Select an existing folder on this computer'})
            result=jobs.start_scan(folder)
            return handler_json(self,202 if result['started'] else 409,{**result,'error':result.get('reason','')})
        if path=='/api/identify':
            limit=payload.get('limit',5)
            if not type(limit) is int or not 1<=limit<=MAX_IDENTIFY_BATCH:
                return handler_json(self,400,{'error':f'Limit must be 1–{MAX_IDENTIFY_BATCH}'})
            offline=payload.get('offline',False)
            if not isinstance(offline,bool):return handler_json(self,400,{'error':'offline must be boolean'})
            if not offline and not acoustid_key():
                return handler_json(self,409,{'error':'Set MELOSHELF_ACOUSTID_KEY first or choose offline mode'})
            result=jobs.start_identify(limit,offline)
            accepted=result['started'] or result.get('nothing_to_do',False)  # an empty queue is not a conflict
            return handler_json(self,202 if accepted else 409,{**result,'error':result.get('reason','')})
        if path=='/api/settings':
            try:reevaluated=self.server.store.update_automation_settings(payload)
            except ValueError as exc:return handler_json(self,400,{'error':str(exc)})
            return handler_json(self,200,{'settings':self.server.store.automation_settings(),'reevaluated':reevaluated})
        if path=='/api/stop':
            jobs.pause_all();return handler_json(self,200,{'stopping':True})
        if path.startswith('/api/jobs/'):
            action={'pause':jobs.pause,'resume':jobs.resume,'cancel':jobs.cancel,'retry':jobs.retry_failed}.get(path.rsplit('/',1)[1])
            if not action:return handler_json(self,404,{'error':'Not found'})
            job_id=payload.get('job_id')
            if not isinstance(job_id,str) or not job_id:return handler_json(self,400,{'error':'job_id is required'})
            result=action(job_id)
            accepted=result.get('started',result.get('ok',False))
            return handler_json(self,202 if accepted else 409,{**result,'error':result.get('reason','')})
        if path=='/api/decision':
            decision=payload.get('decision');f=payload.get('path');recording_id=payload.get('recording_id','')
            if not isinstance(f,str) or decision not in ('accepted','rejected','pending'):
                return handler_json(self,400,{'error':'Invalid decision'})
            try:ok=self.server.store.set_decision(f,decision,recording_id=recording_id)
            except ValueError as exc:return handler_json(self,400,{'error':str(exc)})
            return handler_json(self,200 if ok else 404,{'saved':ok,'note':'Recording decision only: album edition unresolved, audio unchanged'})
        return handler_json(self,404,{'error':'Not found'})


def create_server(*, db_path: Path | None=None, html_path: Path | None=None, port=0, **options):
    db_path=Path(db_path) if db_path else Path.home()/'.meloshelf'/'library.sqlite3'
    html_path=Path(html_path) if html_path else Path(__file__).parents[1]/'presentation'/'web'/'index.html'
    return MeloShelfServer(('127.0.0.1',port),db_path,html_path,**options)
