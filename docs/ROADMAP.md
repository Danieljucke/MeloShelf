# MeloShelf release status and roadmap

## Public release and local candidate

**v0.3.1 remains the public release.** The local 0.4.0 application and review package are not published.
Owner approval, reconciliation with public main, final source/artifact verification, tagging and release publication are separate gates.
No dates or automatic publication are promised. See the [review/integration checklist](../RELEASE_REVIEW.md).

## Completed for the 0.4.0 candidate

- [x] Native Windows WebView2 application with a centered borderless splash, normal main-window controls, single-instance focus and safe close.
- [x] Qualified background-processing scenarios without observed CMD/console flashes.
- [x] Existing-destination indexing, exact/recording duplicate evidence, conservative quality recommendations and four explicit review choices.
- [x] Reviewed journaled replacement, retained prior copies, collision handling, interruption recovery and repeat-merge checks.
- [x] Preservation of distinct album occurrences and recording variants where their evidence differs; uncertain matches are not automatic replacements.
- [x] Library Health diagnostics and previewed one-file reindexing.
- [x] SQLite-safe profile backup, validation, isolated restore and guarded current-profile restore after a verified recovery checkpoint.
- [x] Schema 32 file-instance binding, stale-fact protection and migration/integrity qualification.
- [x] Artist/album browsing, permitted artwork caching and conservative identity/provenance handling.
- [x] Shared responsive spacing, wrapping segmented controls, stable mobile header and Light / Dark / Same as Windows appearance.
- [x] Windows installer/portable qualification and illustrated release-review documentation, including numbered guides and original captures.

Duplicate merging, Health and Backup/Restore are implemented and qualified within their documented limits; they are not unfinished roadmap features.
The installed baseline passed 2,141 tests with 6 skips and a 39-case installed duplicate matrix. Narrow later splash/restore corrections passed 79 focused checks.
Subsequent documentation/notice metadata checks are recorded separately in the local release manifest. Historical installed evidence does not mean every later package was reinstalled.

## Continuing limitations

Natural-recording recognition/duplicate accuracy and general perceptual quality are not established by the synthetic qualification.
Unknown real FLAC ancestry remains insufficient evidence. Artwork coverage depends on identity, permissions, provider availability and retry rules.
TheAudioDB remains disabled for the public release under the current policy. Google Fonts CSS requests remain in the frontend; offline fonts are not completed.
Health may report a changed file without classifying a tags-only edit. Profile backup excludes audio and credentials.
Packages are unsigned, seven translations are drafts, and physical Windows/DPI/monitor coverage is limited.

## Future ideas — not part of this release

- [ ] Human-labelled recognition and natural-duplicate accuracy measurement.
- [ ] Broader physical Windows/display-scale testing, signing and native-language translation review.
- [ ] Bundle/remove external webfont requests after a separate design/licensing decision.
- [ ] Whole-organize-run Undo interface; existing review-action/consolidation Undo and replacement recovery have narrower scope.
- [ ] Watched folders with explicit previews, a full metadata-conflict editor and an album-edition picker.
- [ ] Easier independently qualified Chromaprint setup, additional organization patterns, playlists or lyrics.
- [ ] Native macOS/Linux packages and broader device/network-drive qualification.

These are retained project ideas, not implemented features or release commitments. New artwork APIs and broad UI redesign are outside the 0.4.0 scope.

[User guide](USER_GUIDE.md) · [File safety](FILE_SAFETY.md) · [Duplicate management](DUPLICATE_MANAGEMENT.md)
