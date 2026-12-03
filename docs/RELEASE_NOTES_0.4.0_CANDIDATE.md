# MeloShelf 0.4.0 candidate notes

This document describes local development work. No 0.4.0 package has been published.

**Qualification verdict: NOT READY.** The local candidate passes the regression suite and builds on Windows, but it
does not yet offer a guarded current-profile restore, and the installer has not completed an isolated install/uninstall
cycle. Library Health reports changed files conservatively; it does not always distinguish a metadata-only edit from
different audio without a deeper recording-level check.

- Release metadata tied to an approved recording is retired when the file at its path changes. Path-bound manual identity
  facts are retained as history but stop applying to a different file version.
- Library → Health checks indexed paths and metadata in the background. An optional folder check finds unindexed audio.
  Reindexing one changed file requires a preview and confirmation and refuses an unresolved organizer journal.
- Settings → Library Backup & Restore creates a consistent SQLite snapshot using SQLite's online backup API, includes
  locally cached pictures, verifies checksums and integrity, and restores only to a new profile. It contains no audio
  files or Windows Credential Manager secrets. Saved source paths may need reconciliation after restore.

Existing limits remain: photo coverage depends on providers; recognition accuracy lacks sufficient labelled ground truth;
some album editions are ambiguous; non-English translations need native review; installer signing may be unavailable.
Third-party album art is shown where permitted and is not embedded into audio without the user's explicit choice and
appropriate permission. The 0.4.0 installer and portable application remain subject to real Windows acceptance.
