# MeloShelf 0.4.0 user guide

This guide describes the published Windows 0.4.0 release. Download it from the [release page](https://github.com/Danieljucke/MeloShelf/releases/tag/v0.4.0).
Start with the [illustrated README](../README.md); use [advanced configuration](ADVANCED_CONFIGURATION.md) for tools and command-line options.

## Start and choose folders

MeloShelf opens a native Windows WebView2 window. A centered borderless splash appears during startup; normal window
controls appear when the interface is ready. WebView2 Evergreen Runtime is required. No console-window flashes were
observed in the qualified background-processing scenarios; diagnostic command-line runs and external tools can behave differently.
Starting the same profile again focuses its existing native instance. On a narrow window, open navigation with the menu button.

Home has **Take music from** and **Put sorted music in** cards. Use **Change** to select each folder; choices are remembered.
The first-run source is the Windows Music folder when it exists. The default destination is **Organized music** in the user profile.
Use disposable copies for a first trial and keep an independent backup of valuable audio.

Supported scan extensions, case-insensitively: `.mp3`, `.flac`, `.m4a`, `.aac`, `.ogg`, `.opus`, `.wav`, `.aiff`, `.aif`.
Files are read recursively. File/directory symbolic links are skipped; a supported extension does not guarantee a readable codec or undamaged file.
The source and destination must be different folders, and neither may contain the other. A file cannot serve as the destination folder.
Cross-drive operation is supported with space checks and verified transfer; it still depends on a connected, writable device.

## Preview, progress and results

**Organize my music** scans and opens a proposal. Expand **See where each song goes** to inspect paths.
**Move my files** confirms the plan. With destination comparison enabled, duplicate review and a separate final confirmation come first.
See [duplicate management](DUPLICATE_MANAGEMENT.md).

Progress shows finding songs, recognizing unknown songs, adding covers and moving files. **Pause** holds work;
**Continue/Resume** resumes eligible work. **Stop** requests cancellation; completed moves are not undone.
Closing during active work asks first and waits for cooperative shutdown. Reopen the same profile and use its offered recovery/resume flow.
Do not remove temporary or recovery files while a journal is unresolved. See [file safety](FILE_SAFETY.md).

Results distinguish organized songs, songs needing help and problems. **Open organized music** opens the destination.
Normal paths follow `Artist/Album/NN - Title.ext`; a known recording without a reliable album can use `Unknown Album`.
Uncertain recordings keep their original filenames in **Songs to check**. That folder name remains fixed across interface languages.
Primary-artist folder handling preserves complete artist credits in tags; collaboration-folder tidying is a separate previewed action in Settings.

## Needs Review: grouped fixes

Open **Needs Review** for recordings that could not be established with enough evidence. Listen and inspect examples before applying a group.
Available quick-fix groups depend on the actual files:

- **Found by name:** catalogue suggestions whose title, artist and duration meet the strong-match rules. They still require review.
- **Artist – Title:** use the parsed name or switch its order when the title comes first.
- **One source folder:** supply a shared artist and/or album; leave a field empty when it should not be applied.
- **No useful name:** recordings such as `track07.mp3` need your information. A generic name is not permission to delete a file.
- **Keep as they are:** leave the remaining files in Songs to check.

Each card shows its own examples and count. No group decision is evidence that every same-named recording is the same artist or version.

## Needs Review: individual corrections

The song list has playback, **Title**, **Artist** and **Album** fields. Draft typing is kept in the interface's local storage;
typing is not yet a confirmed file move. **Skip** defers a row; **Bring back** returns it. A conflicting previous choice requires
**Replace my earlier choice**. Title and artist are required for sorting; the album may remain empty.

Check the ready count, then use **Sort N songs** or **Leave the rest as they are**. The latter sorts ready songs and keeps the others in review.
Review operations offer an **Undo** message where supported. Undo is scoped to that review action, checks current files and may report items
it could not return; it is not a whole-library or whole-organize-run Undo. Keep the recovery explanation and result messages.

Saved corrections can teach filename order for a source folder, repeated short pieces of unwanted filename text, and a preferred artist spelling.
Noise removal needs agreement from at least two distinct corrected files; conflicting folder-order evidence can remain undecided.
Lessons improve review suggestions only: they do not override reliable tags/acoustic evidence or independently authorize automatic sorting.
**Settings → Learned from your fixes → Forget** removes a lesson. Undoing a review batch forgets that batch's lessons.
MeloShelf does not train a general recognition model from these edits.

## Library and Settings

Library searches artists, albums and songs and sorts by **Artist A to Z**, **Recently added** or **Most songs**.
Open an artist for albums, tracks, **Songs without an album** and **Also featured on** where applicable. Playback uses the local files.
An initials placeholder means there is no accepted photo; it is not a verified artist image.

Settings supports **Light**, **Dark** and **Same as Windows**. The last follows the system color preference exposed by WebView2;
explicit light/dark choices override it. Language and appearance are saved. The seven non-English translations remain drafts.
Ordinary preferences save as changed; use the page's Save action for credentials/contact details when shown.
Recording certainty controls are **Very sure**, **Sure (recommended)** and **Fairly sure**. They do not choose an album edition.
Optional artwork and cover embedding are separate settings. See [recognition and metadata](RECOGNITION_AND_METADATA.md).

## Health, backups and maintenance

**Library → Library Health** checks indexed paths and metadata. An optional folder includes unindexed audio; the deeper option checks decoder access.
Findings are reports, not silent cleaning. Reindexing a changed file has a preview and confirmation; some changes cannot be classified as tags-only versus changed audio.

**Settings → Library Backup & Restore** creates and verifies an archive of the database and cached pictures, excluding audio and secret keys.
Restore into a new profile or preview guarded current-profile replacement. The latter saves a recovery backup and applies after restart.
Saved paths can need reconciliation on another computer. [Backup safety and local storage](FILE_SAFETY.md#profile-backups-and-local-storage)
explain the difference between a profile backup, replacement recovery and an independent audio backup.
