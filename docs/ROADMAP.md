# MeloShelf release status

## 0.3.1 — published

The public Windows installer and portable package remain version 0.3.1. Their published source is the `v0.3.1` tag.

## 0.4.0 — local release candidate, READY WITH LIMITATIONS

Scope is limited to stale metadata protection, Library Health, Library Backup & Restore, recovery regression, Windows
packaging, documentation and translations. A feature is complete only after its acceptance checks pass.

| Gate | Status |
|---|---|
| Same-path replacement cannot reuse stale release or path-bound human facts | Passed synthetic and real-file tests, including preserved size and timestamp; schema 32 binds manual corrections to file instances |
| Library Health diagnostics and previewed one-file reindex | Implemented; quick check benchmarked through 50,000 disposable files; some diagnostic distinctions remain incomplete |
| WAL-safe backup, validation and isolated restore | Passed representative 2,163-track isolated restore and byte checks |
| Replace the current profile from Settings | Passed preview, recovery checkpoint, staged startup swap and rollback tests; passed installed-build disposable-profile acceptance |
| Organizer journal and move recovery regression | Passed automated tests; a complete packaged organization scenario remains unverified |
| Portable Windows build and startup | Built, checksummed, extracted and cold-started |
| Windows installer build and installation cycle | 0.3.1 removed; 0.4.0 systemwide install, uninstall and reinstall passed; final active schema 32 profile is empty and healthy |
| Full regression, migration and artwork preservation | 2,076 passed, 6 skipped; isolated schema 29→32 integrity verified and 349/847 cached photos retained |
| Responsive UI spacing and header consistency | 70 local screenshots across five widths and two themes, plus eight 200% long-label checks; no measured overflow, clipping or route header variation |

The quick Health check took 0.238 s for 5,000 files, 0.526 s for 10,000, and 2.400 s for 50,000 on synthetic
present-file libraries. These measurements exclude file creation and do not establish performance on slow or removable
drives. Automatic repair remains limited to previewed one-file reindexing; missing-file reconnection and derived-data
rebuilds are not provided. Installed-build organization with disposable audio was not exercised; the automated organizer
regression suite passed.

Outside 0.4.0: advanced duplicate management, whole-run Undo UI, watched folders, a full metadata conflict editor,
album edition picker, playlists, lyrics, new artwork providers, native macOS/Linux packages and broad UI redesign.

This file is the development status source of truth. The public README download section describes the published 0.3.1 binaries.
