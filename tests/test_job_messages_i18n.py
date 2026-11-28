"""An internal job failure shows the exception class, never the exception's text (it can hold a private path).

The job card that displayed job messages has left the page; the server still reports the failure, and this test
holds that answer to the rule.
"""
import json

from test_jobs import database, job_of, make_service  # noqa: F401


def test_an_unexpected_job_failure_shows_the_exception_class_not_its_text(tmp_path, database):
    root = tmp_path / 'music'
    root.mkdir()
    (root / 'a.mp3').write_bytes(b'x' * 64)
    service = make_service(database)

    def broken(job, control):
        raise ValueError('cannot open C:/Users/someone/Private/library.db')

    service._run_scan = broken
    result = service.start_scan(str(root))
    assert service.wait(result['job_id'], 20)
    job = job_of(service, 'scan')
    assert job['error']['code'] == 'internal_error'
    assert job['message'] == 'ValueError'
    assert 'Private' not in json.dumps(job) and 'someone' not in json.dumps(job)
