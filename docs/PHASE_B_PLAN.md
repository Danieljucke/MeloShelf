# Phase B plan — album-aware matching and the automation workflow

## Entry criteria (not yet met)

Phase A is **not** complete. Before Phase B starts, these must be satisfied:

1. Chromaprint (`fpcalc`) runs from the application, verified on a real file.
2. A controlled live identification of 20–50 representative tracks succeeds with real credentials,
   with provider request counts, cache hits and timings recorded.
3. The Review cards show `AUTO_APPROVED` distinctly from user decisions.
4. The release documentation (`README.md`, `docs/ARCHITECTURE.md`) reflects the final state.

## Milestones

**B1 — Edition evidence (tests first).** Release and release-group metadata from MusicBrainz is
stored per candidate (already partly stored as `release_details`). Classify each release as
original album, deluxe/expanded, remaster, single/EP, compilation, soundtrack, live, remix,
multi-disc. RED tests for each class and for ambiguous and conflicting metadata.

**B2 — Edition ranking.** Rank editions by evidence (track count, duration match, release date
consistency with tags, primary type). Never choose automatically when several editions remain
plausible; record `EDITION_PENDING` (already defined in `domain/decisions.py`).

**B3 — Edition selection in QA.** One decision per album, applied to its tracks, reversible.

**B4 — Re-validation.** A changed edition re-checks dependent track decisions without
discarding user decisions.

## Dependencies

- Canonical artist identity (`domain/artists.py`) is the basis for album-artist grouping.
  Catalogue IDs should be stored when available.
- Phase C artwork depends on confirmed release identifiers from B2/B3.

## Out of scope for Phase B

- Any file move, rename, tag write or deletion. These stay disabled until the safety engine
  (transaction journal, backups, verification and crash recovery) passes its own TDD and
  real end-to-end qualification.
