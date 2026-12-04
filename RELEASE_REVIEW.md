# MeloShelf 0.4.0 owner review

**Development-repository preview authorized; production release remains unpublished.** No branch merge, release tag or GitHub Release is authorized by this preview push.

The owner authorized a preview in [MeloShelf-development](https://github.com/Danieljucke/MeloShelf-development).
Its existing `dev` has a README commit absent from local dev, so it is preserved. The prepared source and documentation
are pushed on [codex/review-0.4.0](https://github.com/Danieljucke/MeloShelf-development/tree/codex/review-0.4.0), without a force-push or merge.
This does not authorize changes to `Danieljucke/MeloShelf`, its main/dev branches, tags, releases or downloads.

Open [README_PREVIEW.html](README_PREVIEW.html) without a server or account. It is an approximate GitHub-style renderer,
not pixel-perfect GitHub output. Review the [staging README](README.md), [publication copy](README_PUBLICATION.md), [publication-copy preview](README_PUBLICATION_PREVIEW.html),
[screenshot contact sheet](SCREENSHOTS_PREVIEW.html), [inventory](SCREENSHOTS_0.4.0.md) and [release notes](RELEASE_NOTES_0.4.0.md).

## Source and branch audit

Public default branch: main. Public latest release was independently checked through its latest-release redirect: **v0.3.1**.
Public main was `5cb39cf5c7d152129073ccb4a1aa6d1768fbfc46`; public dev was `8d3d1f27bcefdfa40b2a457faaad4ebb79b35ac1`.
Read-only fetch updated local tracking references; it did not update either remote branch.

At earlier packaged source `08d2ced41707b5ea063b3f94c63b13ce5068f5e8`, main had **6 remote-only / 213 local-only** commits;
remote dev had **0 remote-only / 31 local-only**. Subsequent local documentation commits add to the local counts.
Main cannot be fast-forwarded to this history. Its six commits cover 0.2.0–0.3.1 packaging, UI, console handling and roadmap work;
overlapping source, packaging, README and roadmap files need deliberate reconciliation. No merge or rebase was performed.

The public preview URL after a separately authorized dev push would be
[github.com/Danieljucke/MeloShelf/tree/dev](https://github.com/Danieljucke/MeloShelf/tree/dev).
**It does not currently show this local README.** A push to dev is public and has not been authorized here.

## Changes from public main

The local candidate includes the native WebView2 host, borderless splash, silent qualified processing, reviewed duplicate
recommendations/replacement recovery, Health, profile backup/guarded restore, identity/artwork preservation, responsive UI and tests.
The README replaces the earlier launcher presentation with a current native-app illustrated guide and accurate safety/limitations text.
Original numbered screenshots remain as historical assets but are no longer used to illustrate 0.4.0. New captures are in their own versioned folder.
The restore screenshot audit found and corrected a response-envelope integration error; counts, schema and confirmed archive hash now reach the dialog.
The owner-review revision replaces the superseded reload splash with a genuine borderless cold-start capture.
Fourteen workflow images now have 44 numbered pink circles, arrows and outlines, paired with instructions as in the Clustriva guide.
These are separate documentation overlays, never fabricated application controls. Original capture bytes are retained in each vector source.

## Evidence and limitations

### Preservation of public 0.3.1 guidance

The actual public-main README at `5cb39cf` was compared with the staged 0.4.0 text. Useful guidance is relocated and checked
against the implementation, rather than deleted or copied with obsolete launch behavior:

| Public 0.3.1 topic | Current 0.4.0 home |
|---|---|
| Needs Review grouped fixes, players, corrections, draft fields and scoped Undo | [User guide](docs/USER_GUIDE.md) |
| Filename order, repeated-noise and artist-spelling lessons; Undo/Forget | [User guide](docs/USER_GUIDE.md#needs-review-individual-corrections) |
| Supported formats, recursive scan, skipped symlinks and equal/nested folder restrictions | [User guide](docs/USER_GUIDE.md#start-and-choose-folders) |
| Recognition setup, thresholds, protected editions, metadata and artwork | [Recognition and metadata](docs/RECOGNITION_AND_METADATA.md) |
| Environment precedence, diagnostic CLI and source/development/build commands | [Advanced configuration](docs/ADVANCED_CONFIGURATION.md) |
| Verified transfer, SHA-256, collisions, locks, interrupted work and local data | [File safety](docs/FILE_SAFETY.md) |
| Software GPL, separate name/logo/screenshot branding and third-party rights | [Branding notice](docs/BRANDING.md) and [third-party notices](THIRD_PARTY_NOTICES.md) |

The old browser/floating-panel instructions and unfinished-duplicate claims are replaced by the qualified native window and reviewed merging.
TheAudioDB is explicitly disabled in the public-release policy; legacy premium adapter/settings code remains present but is not an approved free integration.
Google Fonts requests remain in both source and packaged HTML and are disclosed. Light, Dark and Same as Windows are all documented.
The source/published-release distinction is retained: none of the local 0.4.0 work is presented as the current public download.

### Qualification evidence

- Final documentation/metadata pass: 38 focused native, launcher, packaged-support and asset tests passed; no full-suite rerun.
- Source and packaged HTML retain the Google Fonts request; the public provider policy keeps TheAudioDB disabled. Legacy premium adapter/settings fields remain present, not promoted as an approved provider.
- Notices retain the full third-party licence texts and existing branding separation, correct the stale v0.3.1 source reference, and explain external font requests.
- Because the notices are bundled, the local packages are refreshed; the manifest records their exact source revision and new checksums. Runtime code/UI behavior is unchanged by this pass.

- Qualified baseline: 2,141 passed, 6 skipped; installed duplicate matrix: 39 cases. Historical evidence remains historical.
- Final focused run: 79 passed, including executing the actual restore UI handler for Cancel and Confirm.
- Final rebuilt native app: corrected restore preview and successful staged restore/restart on a disposable profile; cached owned demo cover served after restart.
- Splash: the current packaged cold-start capture has no caption or window buttons; main restores standard controls without changing outer bounds. Only a disposable database transaction was briefly held for capture; no product delay was added.
- The installed copies and original music were left untouched during preparation. These rebuilt packages were not installed over them.
- Screenshots are approximately 1066×814 because the available working area limited native window width. They are real native captures, not 1280px screenshots.
- Full regression and installed acceptance were not rerun for these narrow presentation corrections; the final manifest separates previous and current evidence.
- Packages remain unsigned; broader physical Windows/DPI coverage, translations and natural-recording accuracy remain documented limitations.

## Publication sequence — prepare only

1. Owner reviews and approves the README, screenshots, release notes and limitations.
2. Obtain separate authorization for any public mutation, including a dev preview push.
3. Integrate approved local development and all six public-main commits using a normal history-preserving merge strategy in an isolated checkout.
   Inspect overlap and resolve conflicts, then run checks appropriate to the actual resolutions. Never force-push or rebase public history.
4. Verify the exact final main commit and corresponding source availability. Build or verify binaries against that revision;
   use the exact packaged-source revision in the refreshed local qualification manifest. The earlier qualified runtime implementation is `08d2ced41707b5ea063b3f94c63b13ce5068f5e8`; this pass changes documentation and metadata, not its behavior.
5. Replace staging-only copy with the approved publication README only when the downloads will be available.
6. With separate authorization, push approved main and create v0.4.0 at the verified release-source commit.
7. Publish the release and upload the installer, portable ZIP, checksums, notices and corresponding-source information.
8. Independently verify every public download hash/link and rendered README.

Do not tag an unmerged development revision as the public release. No private reports, profiles, audio, credentials,
build workspaces or qualification datasets belong in public source. GPL source and third-party notices must remain available.

## Review outcome

Local presentation and package preparation are complete for owner review. Publication remains gated on owner approval,
safe reconciliation of diverged main, and artifact/source verification against that final main revision.
The GitHub API was rate-limited during the audit; the public latest-release redirect and Git references were verified independently.
