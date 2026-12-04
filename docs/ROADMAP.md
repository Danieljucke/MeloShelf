# MeloShelf release status

## 0.3.1 — published

The public Windows installer and portable package remain version 0.3.1. Their published source is the `v0.3.1` tag.

## 0.4.0 — local release candidate, READY with documented limits

Scope covers stale metadata protection, Library Health, Library Backup & Restore, safe duplicate merging, recovery
regression, the native WebView2 desktop, Windows packaging, documentation and translations. A feature is complete only
after its acceptance checks pass. Native per-user upgrade/reinstall and the administrator-approved all-users upgrade
passed. Both installed executables match the qualified build, and the all-users application cold-started on the preserved
profile. Cross-install launch focuses the existing instance without starting a second backend.

| Gate | Status |
|---|---|
| Same-path replacement cannot reuse stale release or path-bound human facts | Passed synthetic and real-file tests, including preserved size and timestamp; schema 32 binds manual corrections to file instances |
| Library Health diagnostics and previewed one-file reindex | Implemented; quick check benchmarked through 50,000 disposable files; some diagnostic distinctions remain incomplete |
| WAL-safe backup, validation and isolated restore | Passed representative 2,163-track isolated restore and byte checks |
| Replace the current profile from Settings | Passed preview, recovery checkpoint, staged startup swap and rollback tests; passed installed-build disposable-profile acceptance |
| Organizer journal and move recovery regression | Passed automated tests, three-artist packaged MOVE/repeat acceptance, forced replacement terminations and actual Windows lock/cross-drive recovery |
| Portable Windows build and startup | Built, checksummed, extracted and cold-started |
| Native WebView2 host, splash and safe close | Passed the embedded renderer, native dialog, muted audio, navigation isolation, kernel instance and paused-work shutdown checks; no automatic browser or floating launcher |
| Native installed duplicate acceptance | 39 disposable-copy cases and two sharing-lock/termination recoveries passed; original music is unchanged |
| Windows installer build and installation cycle | Native per-user upgrade, uninstall/reinstall, approved all-users upgrade and normal-user cold startup passed. Both installations match the qualified executable; all existing schema 32 profile records remain unchanged |
| Full regression, migration and artwork preservation | Qualified native baseline: 2,141 passed, 6 skipped; final presentation/restore-preview corrections: 79 focused checks passed; prior isolated schema 29→32 integrity and 349/847 cached-photo preservation remain recorded |
| Responsive UI spacing and header consistency | 70 local screenshots across five widths and two themes, plus eight 200% long-label checks; no measured overflow, clipping or route header variation |

The quick Health check took 0.238 s for 5,000 files, 0.526 s for 10,000, and 2.400 s for 50,000 on synthetic
present-file libraries. These measurements exclude file creation and do not establish performance on slow or removable
drives. Automatic repair remains limited to previewed one-file reindexing; missing-file reconnection and derived-data
rebuilds are not provided. The existing installed build passed its earlier isolated MOVE smoke; the completed duplicate
extension was qualified in Windows packages, and the native per-user candidate was subsequently installed and reinstalled
without changing any existing profile records.

Outside 0.4.0: whole-run Undo UI, watched folders, a full metadata conflict editor,
album edition picker, playlists, lyrics, new artwork providers, native macOS/Linux packages and broad UI redesign.

This file is the development status source of truth. The public README download section describes the published 0.3.1 binaries.

### Duplicate-merging acceptance

The Home opt-in indexes existing destination audio, caches complete evidence, preserves album occurrences and versions,
and reports internal byte duplicates. Four review choices and conservative quality recommendations lead to a second
confirmation before replacement. A replacement stages and verifies the selected file, preserves the prior file in sibling
recovery storage, publishes without overwrite and reconciles each file's own identities and human decisions. Resume uses
the confirmed journal. Retained sources are reported explicitly and are never cleaned automatically.

The unchanged 50-file natural sample passed packaged MOVE, restart and repeat checks: NF 12 moved, Chris Brown 12 moved
(2 to Needs Review), Lecrae 0 incoming. Original destinations and decoded audio were preserved, and repeats moved nothing
with zero hash/decode reads. Cross-encoding quality uses explicitly controlled PCM lineage; unknown library FLAC ancestry
remains insufficient evidence. The qualification report distinguishes actual music, known derived fixtures and synthetic
quality controls in the private local report `docs/DUPLICATE_MERGE_0.4.0_QUALIFICATION.md`.

Limits remain explicit: no general perceptual-quality claim, no human-labelled natural recording accuracy figure, and no
end-to-end real-music 5k/10k/50k merge benchmark. Existing synthetic candidate-index timings with 1,000 incoming records
were 0.082 s / 0.137 s / 0.794 s for 5k / 10k / 50k destination records, excluding filesystem and decoder costs.
Approximate acoustic matches and container or bitrate claims authorize no automatic replacement. No real-library transfer
is authorized or scheduled. No package was pushed, tagged or published.
