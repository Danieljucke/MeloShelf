# MeloShelf 0.4.0 screenshot inventory

Real Windows Graphics Capture images of the packaged native WebView2 application. No mockups, painted UI, private
recordings or third-party album/artist images. Synthetic recordings, fictional test credits, owned MeloShelf logo as a
demo cover, and built-in initials only. No audio is included in source. Demo paths contain no personal username.

Captured at the available native working-area size (approximately 1066×814), not an asserted 1280px physical viewport.
Dark theme is used consistently. Numbered states cover Home, folders, real progress, preview, comparison, explicit choices,
library/album, unresolved track, actual Health findings, verified backup, guarded restore, Settings and the borderless splash.
The splash image is a genuine cold-start capture of the unchanged packaged executable (application source 08d2ced),
with no Windows title bar or window buttons. Only its disposable database transaction was held briefly to capture startup;
there is no artificial delay in the product. The superseded reload image is excluded from publication assets.

Initial captures used the rebuilt borderless source 9ad3dc4. Guarded restore uses corrected source 08d2ced.
The only UI difference is the restore-response destructuring; other pictured components are unchanged in the final package.
Every capture was inspected visually before inclusion. Original JPEGs are bounded native captures with no retouching.
The numbered guides are separately labelled documentation overlays: pink circles, arrows and outlines, with matching instructions.
Their SVG source embeds the exact original JPEG bytes. PNG exports are used for reliable GitHub image display.
The splash remains unannotated, as in the Clustriva opening guide. No Clustriva UI or branding is copied into MeloShelf.

| Image | Dimensions | Bytes | SHA-256 |
|---|---|---:|---|
| [01-native-home.jpg](Assets/screenshots/v0.4.0/01-native-home.jpg) | 1066×813 | 63289 | `20f24af0a725ee3a0ffb2b1d0ca7ea00c69ec87b1cb2273e63800ee05f09393d` |
| [02-source-destination.jpg](Assets/screenshots/v0.4.0/02-source-destination.jpg) | 1066×813 | 63426 | `229ecf32b04abb81addbb404210693c2b61cf7d53af7241840032f53e5789693` |
| [03-processing-progress.jpg](Assets/screenshots/v0.4.0/03-processing-progress.jpg) | 1066×813 | 51153 | `0f75c9147ebbb4d197838f18a27718a62ef64530cf0932f005d53ac50cd689b6` |
| [04-organize-confirmation.jpg](Assets/screenshots/v0.4.0/04-organize-confirmation.jpg) | 1066×813 | 57827 | `8a8489584727d9e0b88d9932e85a69296c530339cc1bffec0d4411d30c202004` |
| [04-organize-preview.jpg](Assets/screenshots/v0.4.0/04-organize-preview.jpg) | 1066×813 | 59937 | `4fe0ae45529d84a78660b6e397c703f376e3acdda9ea137212bab14884d443fa` |
| [05-duplicate-comparison.jpg](Assets/screenshots/v0.4.0/05-duplicate-comparison.jpg) | 1066×813 | 79304 | `703228d9a66f960394b428fd33c9364b2e713e737195f937de23d9811a7cc812` |
| [06-duplicate-review.jpg](Assets/screenshots/v0.4.0/06-duplicate-review.jpg) | 1066×813 | 79270 | `e0ef80237d77db50f28aae5615432213437b994ff20842dd17c67485deb8acd1` |
| [07-artist-album.jpg](Assets/screenshots/v0.4.0/07-artist-album.jpg) | 1066×813 | 39859 | `cd1696ad38d6665e03d4a3eba1f5b798bcd613bd798e5936f48513e3645bebe3` |
| [07-library.jpg](Assets/screenshots/v0.4.0/07-library.jpg) | 1066×813 | 48365 | `8e630a05a4c770088a89fa2a88bae1b927ee3e70bfb78a0b1acd836d715b662a` |
| [08-needs-review.jpg](Assets/screenshots/v0.4.0/08-needs-review.jpg) | 1066×813 | 65065 | `6dc63b846373d2cb27c61dd78dd914968e291d3ebb823abc264130277ac0ac8d` |
| [09-library-health.jpg](Assets/screenshots/v0.4.0/09-library-health.jpg) | 1066×813 | 67934 | `de53fdbe78f11fd16317e3e6834e8196019f260415e8c8ccbc7a436e7116675b` |
| [10-backup-restore.jpg](Assets/screenshots/v0.4.0/10-backup-restore.jpg) | 1066×813 | 81003 | `ce6d6ff23275a7e12ce11c191b4bf983aa663c6ebec75e8712921e52a9cd2fcf` |
| [10-guarded-restore-preview.jpg](Assets/screenshots/v0.4.0/10-guarded-restore-preview.jpg) | 1066×813 | 66043 | `006fd4aa7fc47f13f12e2d9fa716989f3a1f16b851c91f8dbd2fdb17a7a0f496` |
| [11-settings.jpg](Assets/screenshots/v0.4.0/11-settings.jpg) | 1066×813 | 73334 | `dd2df1c355658a07c251b3a1349a948935a72fffef7721d6898b0418a67bc9c3` |
| [12-borderless-splash.jpg](Assets/screenshots/v0.4.0/12-borderless-splash.jpg) | 1080×820 | 19266 | `258f92c23e0ed7d47bc0000e22b63d48f3fef03028b543533d3bab873dbb7be4` |

## Numbered documentation guides

Regenerate the exact vector overlays with `node scripts/build_screenshot_guides.mjs`. The coordinate map and explanations are in [callouts.json](Assets/screenshots/v0.4.0/callouts.json).

### 01-native-home

[PNG guide](Assets/screenshots/v0.4.0/guides/01-native-home-guide.png) · [Vector source](Assets/screenshots/v0.4.0/guides/01-native-home-guide.svg) · [Original capture](Assets/screenshots/v0.4.0/01-native-home.jpg)

1. Choose the incoming music folder with Change.
2. Choose the destination for the organized library.
3. Enable destination comparison when you want to review duplicate copies.
4. Organize my music opens the preview; this button does not confirm a move.

### 02-source-destination

[PNG guide](Assets/screenshots/v0.4.0/guides/02-source-destination-guide.png) · [Vector source](Assets/screenshots/v0.4.0/guides/02-source-destination-guide.svg) · [Original capture](Assets/screenshots/v0.4.0/02-source-destination.jpg)

1. Choose the incoming folder. Use disposable copies for an initial trial.
2. Choose the organized destination. Existing files can be indexed without moving them.
3. Turn on Compare with existing destination music to inspect duplicates.
4. Open the organization preview. Review and confirmation follow before any move.

### 03-processing-progress

[PNG guide](Assets/screenshots/v0.4.0/guides/03-processing-progress-guide.png) · [Vector source](Assets/screenshots/v0.4.0/guides/03-processing-progress-guide.svg) · [Original capture](Assets/screenshots/v0.4.0/03-processing-progress.jpg)

1. Follow scanning, recognition, covers and organization in the progress panel.
2. Pause work when you need to stop and continue later.
3. Stop requests cancellation of the current run. It does not undo completed moves.

### 04-organize-preview

[PNG guide](Assets/screenshots/v0.4.0/guides/04-organize-preview-guide.png) · [Vector source](Assets/screenshots/v0.4.0/guides/04-organize-preview-guide.svg) · [Original capture](Assets/screenshots/v0.4.0/04-organize-preview.jpg)

1. Expand See where each song goes to inspect proposed destination paths.
2. Confirm Move my files only after checking the proposal. Cancel leaves this plan unconfirmed.

### 04-organize-confirmation

[PNG guide](Assets/screenshots/v0.4.0/guides/04-organize-confirmation-guide.png) · [Vector source](Assets/screenshots/v0.4.0/guides/04-organize-confirmation-guide.svg) · [Original capture](Assets/screenshots/v0.4.0/04-organize-confirmation.jpg)

1. Read the final counts for moves, retained sources, replacements and deferred sources.
2. Check the recovery and source-retention explanation before proceeding.
3. Move my files confirms the reviewed plan. Recommendations alone never authorize replacement.

### 05-duplicate-comparison

[PNG guide](Assets/screenshots/v0.4.0/guides/05-duplicate-comparison-guide.png) · [Vector source](Assets/screenshots/v0.4.0/guides/05-duplicate-comparison-guide.svg) · [Original capture](Assets/screenshots/v0.4.0/05-duplicate-comparison.jpg)

1. Compare the incoming and existing copies, including tags, encoding information and playback.
2. Read the recording evidence and quality recommendation. This demo has explicitly recorded synthetic lineage.
3. Choose a review action. An uncertain comparison does not automatically permit replacement.
4. Next opens a separate final confirmation before the plan can run.

### 06-duplicate-review

[PNG guide](Assets/screenshots/v0.4.0/guides/06-duplicate-review-guide.png) · [Vector source](Assets/screenshots/v0.4.0/guides/06-duplicate-review-guide.svg) · [Original capture](Assets/screenshots/v0.4.0/06-duplicate-review.jpg)

1. Keep existing retains the destination copy and leaves the skipped incoming source untouched.
2. Use incoming proposes replacement. The old copy is retained in recovery storage after confirmation.
3. Keep both preserves both copies using collision-safe handling.
4. Review later leaves the incoming source in place for a later decision.

### 07-library

[PNG guide](Assets/screenshots/v0.4.0/guides/07-library-guide.png) · [Vector source](Assets/screenshots/v0.4.0/guides/07-library-guide.svg) · [Original capture](Assets/screenshots/v0.4.0/07-library.jpg)

1. Search artists, albums or songs in the organized library.
2. Open an artist card to browse albums and play songs. Initials are placeholders, not verified artist photos.

### 07-artist-album

[PNG guide](Assets/screenshots/v0.4.0/guides/07-artist-album-guide.png) · [Vector source](Assets/screenshots/v0.4.0/guides/07-artist-album-guide.svg) · [Original capture](Assets/screenshots/v0.4.0/07-artist-album.jpg)

1. Album artwork displays here. This demonstration uses the owned MeloShelf logo as its cover.
2. Browse the album title and its tracks.
3. Use the track player to listen inside MeloShelf.

### 08-needs-review

[PNG guide](Assets/screenshots/v0.4.0/guides/08-needs-review-guide.png) · [Vector source](Assets/screenshots/v0.4.0/guides/08-needs-review-guide.svg) · [Original capture](Assets/screenshots/v0.4.0/08-needs-review.jpg)

1. Listen to the unresolved recording before entering a correction.
2. Enter the title, artist and album you can establish. The screenshot shows an actually unresolved synthetic track.
3. Sorting remains disabled until songs are ready. Review the corrections before confirming.

### 09-library-health

[PNG guide](Assets/screenshots/v0.4.0/guides/09-library-health-guide.png) · [Vector source](Assets/screenshots/v0.4.0/guides/09-library-health-guide.svg) · [Original capture](Assets/screenshots/v0.4.0/09-library-health.jpg)

1. Optionally choose a folder to include unindexed audio in the check.
2. Check library starts diagnostics without silently repairing music.
3. Inspect the status and findings. These real demo results include missing tags and one unindexed file.

### 10-backup-restore

[PNG guide](Assets/screenshots/v0.4.0/guides/10-backup-restore-guide.png) · [Vector source](Assets/screenshots/v0.4.0/guides/10-backup-restore-guide.svg) · [Original capture](Assets/screenshots/v0.4.0/10-backup-restore.jpg)

1. Choose the local backup archive path.
2. Create a backup or validate an existing archive. Audio and secret keys are excluded.
3. Restore to a new profile, or preview a guarded replacement of this profile. Music files stay separate.

### 10-guarded-restore-preview

[PNG guide](Assets/screenshots/v0.4.0/guides/10-guarded-restore-preview-guide.png) · [Vector source](Assets/screenshots/v0.4.0/guides/10-guarded-restore-preview-guide.svg) · [Original capture](Assets/screenshots/v0.4.0/10-guarded-restore-preview.jpg)

1. Compare the actual current and backup counts, cached pictures and schema.
2. Read the recovery-backup and restart requirements. Credentials and music remain in place.
3. Confirm only the intended profile replacement, or Cancel. Applying the restore requires a restart.

### 11-settings

[PNG guide](Assets/screenshots/v0.4.0/guides/11-settings-guide.png) · [Vector source](Assets/screenshots/v0.4.0/guides/11-settings-guide.svg) · [Original capture](Assets/screenshots/v0.4.0/11-settings.jpg)

1. Choose whether sufficiently supported recordings may be approved automatically; album editions are still protected.
2. Choose the certainty threshold. The selected option keeps the same internal spacing as its siblings.
3. Control automatic album-cover and artist-photo lookup. Provider requirements still apply.
