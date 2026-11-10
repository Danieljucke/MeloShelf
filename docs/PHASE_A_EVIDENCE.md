# Phase A — evidence and status

This document separates what was **tested with real tools**, what was **tested with
mocked providers**, and what is **blocked**. A feature is not listed as complete
because its code exists.

## Test results (local, Windows 11, Python 3.13)

| Run | Result |
| --- | --- |
| `pytest` (full suite, mocked providers) | 212 passed, 4 skipped |
| Skipped: `test_live_providers.py` ×3 | BLOCKED — `MELOSHELF_ACOUSTID_KEY`, `MELOSHELF_MUSICBRAINZ_USER_AGENT` and `MELOSHELF_LIVE_AUDIO` are not set |
| Skipped: symlink test | Windows requires privilege to create symlinks |

The SQLite concurrency suite (`tests/test_sqlite_concurrency.py`) is part of the full run and passes.

## RED → GREEN evidence

RED means the test was run and failed for the stated reason before the implementation existed.
Where a test was written after its implementation, that is stated.

| Area | RED evidence | GREEN |
| --- | --- | --- |
| SQLite lock (phase 0) | 13 failed / 1 passed against the original code | all pass after `infrastructure/database.py` |
| HTTP reliability (`test_http_reliability.py`) | collection error: retry/limiter API did not exist | 75 passed with the retry implementation |
| Evidence scoring (`test_matching.py`, `test_recognition_evidence.py`) | collection error: `domain.matching` / `domain.outcomes` did not exist | 133 passed |
| Durable jobs (`test_jobs.py`) | written **after** the job implementation; no RED run was recorded for the first 21 tests. A later time-budget test was observed RED (`[0] == [2]`) | 21 + 1 passed |
| Web activity (`test_web_activity.py`) | 13 failed before the endpoints existed | 14 passed |
| Pipeline (`test_pipeline.py`) | written **after** the implementation; one wrong count in the test itself was corrected | 17 passed |
| Keyboard focus, cancelled-job error | focus test RED (`1 failed`), then GREEN after `autofocus`; cancelled-error test RED (`1 failed`), then GREEN | pass |
| Auto-approval policy (`test_auto_approval.py`) | collection error: `domain.decisions` did not exist | all 10 acceptance cases and helpers pass |
| Canonical artist identity (`test_artist_identity.py`) | collection error: `domain.artists` did not exist | 10 passed |

## Recognition: real versus mocked

| Stage | Status | Evidence |
| --- | --- | --- |
| Tag reading (Mutagen) | REAL | Scanned the real `G:\Music` folder (see below) |
| Chromaprint `fpcalc` | BLOCKED | Found at `C:\Tools\chromaprint\fpcalc.exe` but it is not on `PATH`, and no AcoustID key is configured. Not executed in the application |
| AcoustID lookup | MOCKED | Deterministic transport in `tests/audio_fixtures.py` |
| MusicBrainz enrichment | MOCKED | Same transport |
| Scoring, decisions, persistence | REAL code, mocked inputs | Pipeline tests |

No claim is made about recognition accuracy on real music. The mocked pipeline proves the
code paths, not the providers.

## Real music folder (`G:\Music`)

Run against a **copy** of the library database; the audio folder was only read.

- Audio files on disk: **5,140**; indexed before: **5,140**; both sets identical.
- Files whose size or modification time changed since the scan: **0**.
- Incremental scan: **5,140 skipped, 0 re-read, 0 removed**, 3.1 s.
- Second scan: identical, 2.9 s, 0 tag reads.
- Every audio file's size and modification time unchanged after both scans: **yes**.
- Database integrity check: **ok**.
- Earlier identification (before this work): 100 attempts, all ended with `fpcalc` missing;
  32 proposals and 68 "no match" are stored from a run that did reach the lookup stage.

Full-library identification was **not** started. The validation sequence requires Chromaprint
and credentials for a 20–50 track controlled test first; those are BLOCKED.

## GUI validation (real browser, real application)

Performed with clicks, not HTTP calls alone. Screenshots were captured in the working session;
they are not committed.

| Check | Result |
| --- | --- |
| Empty library shows empty states, no sample data | Passed |
| Scan via mouse and via keyboard (Tab to button, Enter, typed path, Enter) | Passed after the keyboard-focus fix |
| Selected folder path displayed | Passed |
| Live progress, current file, counters, elapsed time | Passed |
| Pause → Paused, Resume → Completed | Passed by real clicks |
| Retry failed (transient failure retried, one of two failures resolved) | Passed by real click |
| Error details dialog | Passed by real click |
| Cancel on an unfinished job | Passed by real click |
| Recovery: job state and folder remain after restart | Passed (the cancelled job's error was cleared by the later fix) |
| Accept recording by click | Passed |
| Narrow window (375 px): no horizontal page overflow on any view | Passed after the layout fix (review and songs tables scroll inside their card) |
| Dark and light themes | Light theme screenshot taken during the session; systematic check not complete |
| Console errors during the flows | None observed |

Not tested: keyboard operation of every popover/menu (none exist yet), screen-reader output,
a full keyboard-only walkthrough of the identification review.

## Performance (synthetic fixtures, `scripts/benchmark_scan.py`)

These are **synthetic** entries: small placeholder files with generated tags. Tag parsing and
audio decoding are not measured. Use the figures to detect regressions, not to predict real speed.

| Measure | 10,000 entries | 50,000 entries |
| --- | --- | --- |
| First full scan, end to end | 7.9 s (1,264 files/s) | 50.8 s (984 files/s) |
| Peak Python memory during scan (tracemalloc) | 2.1 MB | 2.1 MB |
| Crash mid-scan, recovery detection | 58 ms | 438 ms |
| Resume after crash | finished the remaining 3,400 without re-reading | finished the remaining 16,800 without re-reading |
| Incremental rescan, nothing changed | 4.1 s, 0 re-read | 22.3 s, 0 re-read |
| Dashboard poll (`activity`) | 47 ms median | 116 ms median |
| Songs page / last page | 4.8 / 9.3 ms | 4.5 / 26.5 ms |
| Songs search | 26 ms | 93 ms |
| Artists aggregate, page 1 | 15 ms | 54 ms |
| Albums aggregate, page 1 | 23 ms | 107 ms |
| Identify queue (next 100) | 27 ms | 119 ms |
| Database size | 15.2 MB | 76.4 MB |
| Integrity check | ok | ok |

Limitations of these figures: the tracemalloc peak counts Python allocations only, not the
SQLite page cache; the disk is a local SSD; the machine was otherwise idle. Speeds on a
network drive or external disk will be lower.

## Known limitations

- Canonical artist grouping has no MusicBrainz artist IDs yet; same-name artists are not separated.
- `/api/activity` recomputes aggregates on each poll; at 50,000 entries it is about 116 ms.
- Real-audio identification has not been run end to end.
- Auto-approval is not yet shown in the interface: the review cards still say "Accepted by you" for user decisions and do not display `AUTO_APPROVED` status.
- The Artist Cleanup view, artwork, localization, QA rounds, sidebar, popovers and Lucide icons are not started.

## Update: live fingerprinting, automation settings and review (this round)

- **Chromaprint:** \pcalc 1.6.1\ runs. The application finds it through the \MELOSHELF_FPCALC\ setting, then PATH.
- **Real fingerprints on a sample of the music folder (read-only):** 40 files sampled; 39 fingerprinted, 1 rejected by fpcalc as undecodable (a real technical failure). Fingerprints were identical on repeated runs (39/39). fpcalc's duration matched the container duration within 0 s for all 39. Median fpcalc time 0.21 s per file. Audio files were unchanged afterwards.
- **Live AcoustID and MusicBrainz lookups in this round:** BLOCKED. No AcoustID key or MusicBrainz contact is set in this environment. A previous run stored 100 real AcoustID lookups and 34 MusicBrainz records in the database copy; those are real provider responses, but their accuracy has not been established.
- **Accuracy of those stored results:** only one file has usable tags, so tag agreement cannot measure accuracy. Against filename text (an independent but weak proxy), 27 of 31 proposals contain both the candidate's title and artist in the filename. The user had accepted 29 of the 32 candidate proposals. Neither is ground truth.
- **Automatic approval policy:** strict approval now needs a matching title, or a matching artist together with a matching length. A length alone, or an artist alone, no longer auto-approves. This changed the policy after the first run exposed the issue.
- **Settings:** GET/POST /api/settings with validation, persistence and controlled reevaluation. Verified by clicks: threshold changed to 90 and saved ("100 results recalculated; your decisions were kept"), then restored to 80.
- **Review UI, verified by clicks on the mocked-provider server:** automatic approval shows "Auto-approved � MeloShelf 99/100" with Reject as the override; Reject shows "Rejected by you" with Reconsider; Reconsider restores the automatic decision; Accept shows "Approved by you" and removes the Accept button.
- **Bugs found and fixed during browser testing:** a stored automatic status ignored a later user rejection; a card read a variable before its declaration (broke Needs-review cards); a stale page offset showed an empty page.
- **Not done:** light-theme and keyboard-only passes of the new controls; manual merge and split (shown disabled); artist photos, artwork, localization, QA rounds and the safety-layout work.


