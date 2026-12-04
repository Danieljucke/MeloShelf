# MeloShelf 0.4.0 candidate notes

This document describes local development work. No 0.4.0 package has been published.

The duplicate-merging extension adds an opt-in Home control, four explicit review choices, conservative cross-encoding
recommendations and journaled recoverable replacement. Recommendations never authorize replacement. Existing destination
music is indexed even in an empty profile; distinct albums and versions are preserved, and internal byte duplicates are
reported without cleanup. Retained source files and recovery locations appear in the result.

The completed regression suite passes 2,121 tests (6 skipped). Replacement tests cover every critical journal boundary,
partial-copy disk-full, permission and unavailable-device failures, database failure on either side of commit, stale
inputs, output collisions and repeated recovery. Three forced Windows terminations recovered in the packaged application,
preserving both files, file identities and human annotations. A real Windows sharing lock followed by C:→F: recovery also
passed. The full private qualification report is retained locally in `docs/DUPLICATE_MERGE_0.4.0_QUALIFICATION.md`;
its audio manifests and screenshots are excluded from the published source.

Controlled quality tests use an explicitly generated PCM master with recorded encoder commands, lineage and hashes.
The WAV and direct FLAC decode to identical PCM. A FLAC derived from MP3 is never promoted as an original lossless source.
These controls demonstrate mechanics, not perceptual superiority or general natural-recording accuracy. Existing library
FLAC ancestry remains unverified. The installed application has not been replaced by these local development packages.

**Prior reliability qualification: READY WITH LIMITATIONS.** Guarded current-profile Restore passed installed-build acceptance on
disposable data; the full regression passed (2,076 passed, 6 skipped); and the systemwide install, uninstall and reinstall
cycle passed. Library Health reports changed files
conservatively; it does not always distinguish a metadata-only edit from
different audio without a deeper recording-level check.

- Release metadata tied to an approved recording is retired when the file at its path changes. Path-bound manual identity
  facts are retained as history but stop applying to a different file instance, including a replacement with the same
  path, size and timestamp. Schema 32 binds verified manual identities to the physical file; legacy corrections without
  sufficient file identity evidence remain available for review.
- Library → Health checks indexed paths and metadata in the background. An optional folder check finds unindexed audio.
  Reindexing one changed file requires a preview and confirmation and refuses an unresolved organizer journal.
- Settings → Library Backup & Restore creates a consistent SQLite snapshot using SQLite's online backup API, includes
  locally cached pictures, verifies checksums and integrity, and restores to a new profile or stages a guarded replacement
  of the current profile at the next startup. The latter first saves a verified recovery backup and rolls back a failed
  swap. It contains no audio files or Windows Credential Manager secrets. Saved source paths may need reconciliation.
- Shared 4 px spacing tokens and card group rules align Health, Settings and Backup controls. Segmented options have
  44 px minimum touch targets and grow for long labels; the mobile grid keeps one stable shared header row. The local
  browser audit captures Home, Library, Artist, Needs Review, Settings, Sorting and Backup/Restore at 320, 375, 390,
  768 and 1280 px in both themes, plus eight 200% long-label checks. The 57 px mobile header, 32 px logo and 40 px
  menu button have consistent measured dimensions across routes. No clipping or horizontal overflow was measured.

Existing limits remain: photo coverage depends on providers; recognition accuracy lacks sufficient labelled ground truth;
some album editions are ambiguous; non-English translations need native review; installer signing may be unavailable.
Third-party album art is shown where permitted and is not embedded into audio without the user's explicit choice and
appropriate permission. The installer passed systemwide install, uninstall and reinstall acceptance; the portable ZIP
passed extraction and cold-start checks.
The installed build was checked for clean startup, Settings, Health, backup, isolated restore, and guarded current-profile
restore. An end-to-end installed-build organization using disposable audio was not exercised; automated organizer tests passed.
