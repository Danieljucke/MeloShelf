"""Preview cleanup cannot reach move recovery, library data, or unrelated jobs."""
import json

from meloshelf.application.preview_cleanup import PreviewCleanup
from meloshelf.infrastructure.database import Database
from meloshelf.infrastructure.match_store import MatchStore


def test_clear_only_completed_marked_preview_jobs_and_is_idempotent(tmp_path):
    db = Database(tmp_path / 'library.sqlite3')
    db.initialize()
    store = MatchStore(db)
    cleanup = PreviewCleanup(db, store, clock=lambda: 1234)
    original = tmp_path / 'song.mp3'
    original.write_bytes(b'original audio')
    with db.write() as connection:
        for job_id, kind, state, purpose in (
            ('old-preview', 'scan', 'completed', 'organize_preview'),
            ('active-preview', 'scan', 'running', 'organize_preview'),
            ('failed-preview', 'scan', 'failed', 'organize_preview'),
            ('ordinary-scan', 'scan', 'completed', ''),
            ('identity-job', 'identify', 'completed', 'organize_preview'),
        ):
            connection.execute('INSERT INTO jobs(id,kind,state,root,params,created_at,updated_at) VALUES(?,?,?,?,?,?,?)',
                               (job_id, kind, state, str(tmp_path), json.dumps({'purpose': purpose}), 1, 1))
            connection.execute('INSERT INTO job_items(job_id,path) VALUES(?,?)', (job_id, str(original)))
        connection.execute("INSERT INTO organize_runs(id,source_root,dest_root,state,created_at,updated_at) VALUES('move',?,?, 'interrupted',1,1)",
                           (str(tmp_path), str(tmp_path / 'output')))
    assert cleanup.preview()['obsolete_previews'] == 1
    assert cleanup.preview()['preview_items'] == 1
    assert cleanup.preview()['temporary_bytes'] == len(str(original).encode('utf-8'))
    assert cleanup.clear()['cleared_previews'] == 1
    assert cleanup.clear()['cleared_previews'] == 0
    assert cleanup.preview()['last_cleanup_at'] == 1234
    with db.read() as connection:
        assert {r[0] for r in connection.execute('SELECT id FROM jobs')} == {
            'active-preview', 'failed-preview', 'ordinary-scan', 'identity-job'}
        assert connection.execute("SELECT COUNT(*) FROM organize_runs WHERE id='move'").fetchone()[0] == 1
    assert original.read_bytes() == b'original audio'
