# MeloShelf 0.4.0 — Smarter Music Organization

**Owner-review candidate. Not published.** Application 0.4.0; Windows file version 0.4.0.0.

## Highlights

A native Windows WebView2 window, centered borderless splash, reviewed duplicate merging, Library Health and guarded profile restore.
The splash has no title bar or Windows controls; the usable application and recovery screen retain normal controls.

## What's new

- Index existing destination music without moving it, even with an empty app database.
- Review Keep existing, Use incoming, Keep both and Review later. Recommendations never approve replacement for you.
- Retain recovery copies for explicitly reviewed replacements. Report destination-internal duplicates without silently cleaning them.
- Check saved files, metadata, decoder access and unindexed files in Library Health. Preview and confirm reindexing.
- Create and validate profile backups, restore to a new profile, or stage guarded current-profile restore after a verified recovery backup.

## Improved

Recording and metadata evidence protect uncertain matches and album editions. Artist/album navigation and persistent artwork caches
support library browsing. Shared spacing, responsive navigation and growing segmented controls improve wrapped labels and text scaling.
The restore confirmation reads the verified preview, including the archive hash required by the confirmation request.

## Reliability and safety

Journaled moves verify the destination before removing a source. Qualified background scenarios produced no observed console-window flashes.
Controlled tests exercised interrupted replacement, Windows sharing locks and cross-drive failures; this does not guarantee every driver or system.
SQLite integrity and schema-migration checks protect existing profile records, corrections and cached artwork; the current profile schema is 32.

Confirmed duplicates can be skipped; skipped and deferred sources remain untouched. Distinct album occurrences are preserved by default.
Better copies may be recommended only with adequate evidence. Unknown FLAC ancestry, high bitrate, size or container alone do not prove superior quality.
Uncertain matches never authorize replacement. Use incoming requires explicit review and confirmation and keeps the previous copy in recovery storage.

Audio is never uploaded to MeloShelf servers. Configured recognition sends fingerprints to AcoustID and metadata/image requests contact providers.
Backups include records and cached pictures, not audio or Windows Credential Manager secrets. Keep a separate audio backup.

## Installation and upgrade

Windows x64 only; installed acceptance was on Windows 11. WebView2 Evergreen Runtime is required.
Upgrade using the installer in the same per-user or administrator-approved all-users scope. Back up the existing profile; no reset is required.
For portable use, extract the entire ZIP and run MeloShelf.exe. Packaged builds do not require Python.
Acoustic recognition needs separately installed Chromaprint/fpcalc and your AcoustID application key. Optional image providers require compatible terms and applicable keys.

## Known limitations

- Unsigned packages; no macOS/Linux qualification. Windows 10 is intended but was not the installed acceptance platform.
- General recognition and natural-recording duplicate accuracy lack sufficient human-labelled measurement.
- Synthetic PCM lineage demonstrates mechanics, not general perceptual superiority. Real-library FLAC ancestry remains unverified.
- Album editions, artist identities and photos can remain unresolved. No promised universal deduplication or photo coverage.
- Health cannot always distinguish changed tags from changed audio. Seven translations are drafts; physical DPI coverage remains limited.
- The 2,141-pass/6-skip full regression is the qualified baseline. Final targeted/package checks are recorded separately in the local manifest.
- Free TheAudioDB artist-name distribution permission is not silently assumed; uncertain public-release use remains disabled.

## Downloads and verification

Local candidates: `MeloShelf-0.4.0-Setup.exe`, `MeloShelf-0.4.0-Windows-Portable.zip` and `SHA256SUMS.txt`.
No v0.4.0 download is live. After authorization, use `Get-FileHash -Algorithm SHA256` and compare with the same release's checksums.
The qualification manifest records exact packaged source. Corresponding source must reach public main before tagging.

## License and credits

[GPL-2.0-or-later](LICENSE), copyright © 2026 Joy Daniel. Preserve [third-party notices](THIRD_PARTY_NOTICES.md).
Thanks to AcoustID, Chromaprint, MusicBrainz, Cover Art Archive, Wikimedia and native host dependencies.
Artwork keeps its original rights. README examples use synthetic audio, owned branding and built-in placeholders.
