# Recovery and checkpoints

This file is tracked so that development can resume after an interruption. The local
checkpoint file `docs/CHECKPOINT.md` is excluded from Git and holds only session notes.

## What survives an interruption

| Interrupted during | Recovery |
| --- | --- |
| A scan | Job and its per-file rows are in SQLite. On restart the job shows **INTERRUPTED**; *Resume* continues with the files not yet committed. Files committed before the interruption are not read again. |
| Identification | Same as a scan. Files with a stored result are not looked up again. |
| A provider outage | Retryable failures are recorded per file. *Retry failed* requeues them. Five consecutive network failures pause the job. |
| The application | The library, cache, decisions and settings are in `library.sqlite3`. Uncommitted batches are rolled back. |

Each write to job state and index rows happens in one transaction, so a crash leaves both or neither.

## Resuming development

```bash
git status
git log --oneline -10
python -m pytest -q
```

Read `docs/PHASE_A_EVIDENCE.md` for what is verified and what is blocked, and
`docs/PHASE_B_PLAN.md` for the next milestones.

## Database location

Default: `~/.meloshelf/library.sqlite3` (Windows: `%USERPROFILE%\.meloshelf\library.sqlite3`).
Use `--db` to choose another file. The schema upgrades itself on start; `user_version` records the version.

To keep a copy before upgrading, close MeloShelf and copy the `.sqlite3` file together with any
`-wal` and `-shm` files next to it.
