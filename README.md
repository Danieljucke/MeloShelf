<p align="center">
  <img src="Assets/MeloShelf-logo.svg" alt="MeloShelf logo: two rose soundwaves on a dark plum rounded square" width="132">
</p>

<h1 align="center">MeloShelf</h1>

<p align="center">A local-first Windows music organizer that identifies tracks, completes missing metadata,<br>
sorts audio files into Artist and Album folders, and sets uncertain songs aside for you to review.</p>

<p align="center">
  <img src="Assets/screenshots/01-home.png" alt="MeloShelf Home screen with the Take music from and Put sorted music in folder cards and the Organize my music button" width="760">
</p>

MeloShelf takes a folder of mixed music and a folder for the organized library. Files whose tags are reliable keep their
own metadata. Files with missing or doubtful tags are identified from their sound. Every file is then moved to
`Artist/Album/NN - Title.ext`. Songs MeloShelf cannot identify with confidence wait in a folder called `Songs to check`,
and you sort them from the Needs Review screen.

It runs on your own computer. The local 0.4.0 candidate hosts the interface in a native Windows WebView2 window,
backed by a service bound only to `127.0.0.1`. Your audio is never uploaded. The published 0.3.1 downloads retain
their earlier browser-based launcher.

## Key features

- **Safe moves.** Nothing moves until you confirm. Each file is copied or renamed to a temporary name, verified with
  SHA-256, published, and only then is the original removed. If anything cannot be verified, the original stays.
- **Crash recovery.** Every step is written to a journal. If the app or the computer stops in the middle of a move,
  the next run settles the interrupted file first, so nothing is lost or duplicated.
- **Identification by sound.** Chromaprint fingerprints are looked up on AcoustID and enriched from MusicBrainz.
  Results are ranked on evidence and are never presented as certain.
- **Quick fixes for whole groups.** Needs Review can settle many songs at once, for example songs named
  `Artist - Title`, songs that all come from one folder, or songs with no useful name. Anything left is listed song by
  song, with a player.
- **Better guesses from file names.** Names written with any kind of dash, with dots or underscores for spaces, with
  track numbers, website tags or "(Official Video)" labels are cleaned up. Waiting songs are looked up on MusicBrainz by
  the title and artist in their name, and MeloShelf learns from the fixes you save. You always confirm the result.
- **An easy library.** Browse your artists in a grid, search and sort them, and open an artist page to see albums,
  songs without an album and songs where the artist is featured. Play songs inside MeloShelf.
- **Album covers and artist photographs.** Covers come from your own files, MusicBrainz and the Cover Art Archive.
  Artist photographs come from Wikimedia Commons through a verified Wikidata artist or its exact linked Wikipedia page, with
  licence and photographer attribution. Temporary provider failures are retried in bounded background passes. Each image is labelled by how sure MeloShelf is, and a cover
  whose album has several editions is only a suggestion. On an artist page you can say **Not this photo**, use **your own
  photo**, or go back to the automatic one. When nothing trustworthy is found, MeloShelf says so instead of guessing.
  Opening an existing library also queues missing pictures in the background when automatic pictures and MusicBrainz are
  configured. You can pause and resume a picture search in Settings. Saved pictures display from the local application
  cache on later launches, including when offline.
- **Details from the release.** For songs it recognised, MeloShelf reads the track number, disc, date, album artist and ISRC from
  the one MusicBrainz release your songs agree on, and fills them in on the organized copy only where the file has none. It
  never replaces a tag, never guesses between editions, and never writes anything from an uncertain match.
- **One folder per primary artist.** `Artist feat. Guest` and `Artist & Guest` are filed under `Artist`, while real group
  names such as `Simon & Garfunkel` are kept whole.
- **Plain settings.** Settings explains each choice in everyday words and saves as you change it. Expert options are
  kept in their own section.
- **Eight interface languages** (English plus seven machine-drafted translations) and a light, dark or Windows-matching
  appearance.

## Download and installation

**Supported platform:** Windows 10 or 11, 64-bit. macOS and Linux have not been tested.

**Windows installer.** Download `MeloShelf-0.3.1-Setup.exe` (a per-user installer with no administrator rights and no
Python needed) or `MeloShelf-0.3.1-portable-win64.zip` (unzip and run `MeloShelf\MeloShelf.exe`) from the
[v0.3.1 release](https://github.com/Danieljucke/MeloShelf/releases/tag/v0.3.1). Check the download against `SHA256SUMS.txt`
from the same release:

```powershell
Get-FileHash .\MeloShelf-0.3.1-Setup.exe -Algorithm SHA256
```

The installer is not code-signed, so Windows SmartScreen will show a warning the first time it is run. Choose **More info**,
then **Run anyway**. The exact source for these binaries is the tag
[v0.3.1](https://github.com/Danieljucke/MeloShelf/tree/v0.3.1) of this repository, and `packaging\build.ps1` rebuilds them
(see [Build from source](#build-from-source)).

Development of 0.4.0 adds Library Health and local backup and restore. These changes are being qualified and are not part
of the published 0.3.1 download. See [release status](docs/ROADMAP.md) and the [candidate notes](docs/RELEASE_NOTES_0.4.0_CANDIDATE.md).

**From source.** You need Python 3.11 or newer.

```powershell
git clone https://github.com/Danieljucke/MeloShelf.git
cd MeloShelf
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[desktop]"
.\.venv\Scripts\python.exe -m meloshelf
```

On Windows, MeloShelf opens its native application window. Install the Microsoft Edge WebView2 Evergreen Runtime if
requested. For a diagnostic service without a window, use `python -m meloshelf --no-browser`.

## Quick start

1. Start MeloShelf. The centered logo splash gives way to Home in the native application window.
2. Check the two folder cards. MeloShelf takes music from your Music folder and puts sorted music in an
   **Organized music** folder next to it. Click **Change** on either card to pick other folders.
3. Click **Organize my music**, read the confirmation, then click **Move my files**.
4. Open **Needs Review** for any songs that could not be identified.

Identification by sound needs Chromaprint (`fpcalc`) and a free AcoustID key. Without them, MeloShelf still sorts songs
with reliable names and tags and sends the rest to Needs Review. Setup is described in step 2 of the guide.

## Step-by-step guide

MeloShelf **moves** your files after you confirm. It does not leave a second copy behind. Keep a backup of anything
irreplaceable before you organize it for the first time.

The app has four places, listed in the menu on the left: **Home**, **Library**, **Needs Review** (with a count of songs
that wait for you) and **Settings**. On a small window the menu opens from a button at the top.

### 1. Install and launch

Run the local 0.4.0 installer and start **MeloShelf** from the Start menu, or run `python -m meloshelf` from source.
The main application uses WebView2 with standard Windows controls, a remembered visible window position and a centered
MeloShelf splash on each cold launch. It opens no browser tab or floating control panel. Starting it again focuses the
existing window. Closing during work pauses at a safe boundary and waits for current backup or restore requests to finish.

The native window needs the [Microsoft Edge WebView2 Evergreen Runtime](https://developer.microsoft.com/microsoft-edge/webview2/),
normally present on supported Windows systems. MeloShelf checks for it and offers installation guidance, Retry, diagnostic
logs and Exit if startup cannot finish. It does not fall back to the old browser launcher. The system browser is used only
when you deliberately open an approved external documentation/provider link. Background fingerprinting, decoding and native
file choosers suppress console windows; their diagnostic failures go to the sanitized local log. Chromaprint and FFmpeg
remain separate tools. No fixed WebView2 browser runtime, Electron or Qt runtime is bundled.

### 2. Set up song recognition

This step is only needed for recognition by sound. You can skip it and come back later. Until it is set up, Home shows a
**Song recognition is not set up** card with a **Set it up (2 minutes)** link to the single guided setup in
**Settings → Expert settings**.

1. **Install the listening tool (Chromaprint).** Download the free Windows build from <https://acoustid.org/chromaprint>,
   open the zip and put the folder in `C:\Tools`. MeloShelf finds it on its own, on your `PATH` and in common install
   folders. You can also give its full path in the guided setup. MeloShelf does not download or bundle it. Click
   **I did it, check again**. No restart is needed.
2. **Paste your recognition key.** Sign in on <https://acoustid.org/new-application>, create a free application key,
   and paste it into the key box in Settings. The key is stored in the Windows Credential Manager when its backend is
   available. The guided setup has one **Test** button. If secure storage cannot be accessed, MeloShelf reports that
   condition without claiming a key was saved.
3. **Email for MusicBrainz (optional).** MusicBrainz asks applications to identify themselves. Enter an email address
   in the guided setup. Without it, MeloShelf skips release details instead of sending anonymous requests.

When running from source, use the project virtual environment (`.venv\Scripts\python -m meloshelf` on Windows).
Another Python interpreter may not have the declared `keyring` dependency and cannot access the Windows credential
backend. Settings shows the database profile path and process serving the page so you can identify a different running
instance.

### 3. Choose the folders

On Home, two cards show where your music comes from and where it goes.

- **Take music from** is the folder MeloShelf reads. It starts on your Music folder. If there is no Music folder, the
  card is empty and asks you to choose one.
- **Put sorted music in** is where the organized library is built. It starts on an **Organized music** folder next to
  your Music folder.

Click **Change** on either card to pick another folder. MeloShelf remembers the folders you choose. It reads
`.mp3 .flac .m4a .aac .ogg .opus .wav .aiff .aif` files in the source folder and its subfolders. Symbolic links are
skipped.

The destination cannot be inside the music folder, and the music folder cannot be inside the destination, so organized
output is never scanned again as source. If the destination is on another drive, MeloShelf says so and checks the free
space before it starts.

<p align="center">
  <img src="Assets/screenshots/01-home.png" alt="Home screen with the Take music from and Put sorted music in cards, each with a Change button, and the Organize my music button" width="760">
</p>

### 4. Check the confirmation

Click **Organize my music**. MeloShelf looks through the source folder without changing anything, then asks
**Ready to sort N songs?**. The confirmation gives honest counts: how many songs go into Artist and Album folders, how
many wait in **Songs to check**, and how many will be recognised first. It also lists where the first songs will go.

Click **Move my files** to start, or **Cancel** to leave everything where it is. This is the only confirmation for a
whole folder. Your songs are moved, not copied, and each one is checked in its new place before the original is removed.

<p align="center">
  <img src="Assets/screenshots/03-preview.png" alt="Confirmation dialog asking to sort 600 songs, with what will happen, a folded See where each song goes list, and the Move my files and Cancel buttons" width="760">
</p>

### 5. Watch the progress

Home then shows the progress in four steps: **Finding your songs**, **Recognising unknown songs**,
**Adding album covers** and **Moving them into Artist and Album folders**. A count shows how many songs are done.
Use **Pause** to hold the run, **Continue** to resume it and **Stop** to end it. The moves already made stay safe.

You can close the window at any time, and MeloShelf continues where it stopped. If the run was interrupted, Home shows
**Resume**.

<p align="center">
  <img src="Assets/screenshots/02-scanning.png" alt="Progress screen with the four steps, a count of songs done, and Pause and Stop buttons" width="760">
</p>

### 6. Read the result

When the run ends, the result shows three tiles: songs sorted, songs that need your help, and problems. If some songs
need you, **Help with N songs** takes you to Needs Review. **Open organized music** opens the organized folder.

<p align="center">
  <img src="Assets/screenshots/04-completed.png" alt="Result screen with three tiles for songs sorted, songs needing help and problems, and the Help with songs and Open organized music buttons" width="760">
</p>

### 7. Explore your library

Click **Library**. It shows a grid of your artists with a summary of how many songs and artists you have. Use the search
box to find an artist by name, and sort by **Artist A to Z**, **Recently added** or **Most songs**.

Open an artist to see the albums with their covers, **Songs without an album**, and **Also featured on** for songs where
the artist appears as a guest. Songs play inside MeloShelf. A banner at the top shows how many songs still need your help,
with a link to **Needs Review**.

<p align="center">
  <img src="Assets/screenshots/05-library.png" alt="Library screen with a search box, a sort menu and a grid of artist cards showing each artist and their song count" width="760">
</p>

<p align="center">
  <img src="Assets/screenshots/07-artists.png" alt="Artist page with the artist's name, album and song counts, and each album with its songs and play buttons" width="760">
</p>

### 8. Sort songs in Needs Review

Needs Review lists the songs that could not be identified with enough certainty. They stay unchanged in the
**Songs to check** folder inside your destination until you tell MeloShelf what they are. The screen has two parts.

- **Quick fixes** settle whole groups at once. Each card says how many songs it covers and offers a button such as
  **Use this for 12 songs**:
  - Songs found by their name. While you look, MeloShelf searches MusicBrainz for the title and artist in each file name
    and shows how far it has got. A song joins this card only when one recording has the same title, the same artist
    and a length within 3 seconds. Each example shows its source, why it is not certain (found by name, not by sound; whether
    the length matches; several releases) and, when the song is on exactly one release, its track and disc. **Not these**
    hides the suggestion for good until you choose **Show them again**; using it brings its track and disc into the file.
  - Songs named `Artist - Title`. MeloShelf reads both from the file name. If the order is the other way round, switch it.
  - Songs from one folder. Give them the same artist, album or both. Leave a box empty to skip it.
  - Songs with no useful name, such as `01.mp3` or `track07.mp3`. Nothing is deleted.
  - Songs to keep as they are. They stay in **Songs to check**.
- **Song by song** lists the rest, 20 to a page. Each row has a player and the **Title**, **Artist** and **Album** fields.
  Your typing is saved as you go. **Skip** sets a song aside for now and **Bring back** returns it. If you already made a
  choice for a song and the new one differs, MeloShelf asks you to confirm with **Replace my earlier choice**.

A bar at the bottom counts the songs that are ready. Click **Sort N songs** to move them into Artist and Album folders,
or **Leave the rest as they are** to sort the ready songs and keep the others in **Songs to check**. A title and an
artist are required. The album may stay empty.

Every sort and every leave shows a short message with an **Undo** button, which stays for eight seconds. Undo puts the
songs back in the list and moves them back to where they were.

MeloShelf learns from the songs you sort here. If your fixes show that the names in a folder put the title first, the
other songs from that folder are read that way too. Text you remove from two or more names, such as `[MP3Juice]`, is
removed from the others, and your spelling of an artist is used from then on. What it learned only improves the
suggestions: nothing is sorted on its own because of it. Undo forgets what the undone songs taught, and Settings lists
every lesson with a **Forget** button.

If you organized music with an earlier version of MeloShelf, a review folder with another name is renamed to
**Songs to check** the first time it is used.

<p align="center">
  <img src="Assets/screenshots/06-review.png" alt="Needs Review screen with quick fix cards, a song-by-song list with a player and Title, Artist and Album fields, and the Sort songs bar" width="760">
</p>

### 9. Change your settings

Open **Settings**. Each change is saved as soon as you make it, and the page confirms with **Saved**.

- **Song recognition** shows whether the listening tool and the key are ready. Until they are, the two guided steps from
  step 2 appear here.
- **Language** and **Appearance** (same as Windows, light or dark).
- **Sort songs on their own.** When it is on, MeloShelf approves a recording it is sure about without asking. It never
  chooses the album edition for you.
- **How sure must MeloShelf be** sets how careful that is: **Very sure** sorts only the songs it is very sure about,
  **Sure (recommended)** suits most people, and **Fairly sure** sorts more songs on their own, so a few may need fixing
  later.
- **Find album covers and artist photos.** Only pictures MeloShelf is sure about are added.
- **Preview and temporary work.** The Clear preview work button shows a confirmation and removes only finished scan records
  explicitly created for organization previews. It preserves songs, corrections, pictures, active jobs and move recovery.
- **Write covers into my organized copies.** Off by default. Covers are shown either way, but cover images belong to their
  owners, so MeloShelf writes one into your files only if you switch this on. It applies to later runs and can be switched off again.
- **Look songs up by their name.** For songs in Needs Review, the title and artist in the file name are sent to
  MusicBrainz to find a match you can confirm. Nothing else is sent, and nothing is sent after an offline run.
- **Learned from your fixes** lists what MeloShelf learned in Needs Review, each with a **Forget** button.
- **Expert settings** holds the options most people never need: the AcoustID key, the email for MusicBrainz, the
  location of the listening tool, the extra picture sources (Fanart.tv and TheAudioDB, each with its own key), **Strict
  checks** (a matching length or artist alone is never enough to sort a song), **Ask me about unclear songs** (when two
  matches are about equally likely, the song waits for you), and **Tidy collaboration folders**.

**Tidy collaboration folders** moves songs from folders named after a collaboration, such as `Artist & Guest`, into the
folder of the main artist. You see a preview first, nothing moves until you confirm, and an undo is offered afterwards.

<p align="center">
  <img src="Assets/screenshots/08-settings.png" alt="Settings screen with the song recognition status card, Language and Appearance choices, the sorting switches and the certainty choices" width="760">
</p>

The screenshots use disposable demonstration files with invented artist names. The demo audio is silent.

## Example organized folder

The destination folder holds one folder per artist, and the **Songs to check** folder for songs waiting in Needs Review.

```
Organized music/
  Lumen Harbor/
    Salt Air/
      01 - Low Tide Radio.mp3
      02 - Salt Air.mp3
      03 - Tidewater.mp3        (credited "Lumen Harbor feat. Mara Velasco", filed under Lumen Harbor)
  The Quiet Orchard/
    Late Bloom/
      01 - Windfall.mp3
  Songs to check/
    01.mp3                       (waiting in Needs Review, original name kept)
    track07.mp3                  (waiting in Needs Review)
```

## Music recognition and artwork sources

| Source | Used for | Needs |
| --- | --- | --- |
| Chromaprint (`fpcalc`) | Audio fingerprint, computed on your machine | Installed by you |
| AcoustID | Matching a fingerprint to recordings. Only the fingerprint and the duration are sent. | Your own free key |
| MusicBrainz | Recording, release and artist details. For songs waiting in Needs Review, the title and artist read from the file name. | Optional contact. The name look-up uses MeloShelf's project page when none is set. |
| Cover Art Archive | Album covers for releases MusicBrainz identified | None |
| Wikimedia Commons | Artist photographs with licence and author | None |
| Fanart.tv (optional) | Fallback artist and album images | Your own key |
| TheAudioDB (optional) | Fallback images | A premium key. Not tested. |

TheAudioDB's shared free key is not used by MeloShelf. Its [published terms](https://www.theaudiodb.com/docs_terms_of_use.php) describe free use for development projects and
restrict app-store publication; they do not clearly cover this public Windows distribution. MusicBrainz artist-image links
are not used as photo licences: an image needs independent identity, source and usage-rights evidence before automatic display.

No cover is written into your files unless you switch on **Write covers into my organized copies**; then only a cover MeloShelf
can confirm is written, and an image you upload yourself. The Cover Art Archive states that its images are copyrighted by
their owners and grants no licence. A cover you accept from a catalogue is stored as your choice together with its source. Images from optional providers are display-only and are never embedded. Accepting one
records your choice, but it is not proof that the provider allows reuse. Read each provider's terms
(<https://fanart.tv/api-docs/api-v3/>, <https://www.theaudiodb.com/free_music_api>) before relying on those images. The Fanart.tv
terms could not be checked automatically when this was written.

Recognition quality depends on what AcoustID and MusicBrainz return. Many songs do not match with enough confidence and are
sent to review. MeloShelf does not claim a recognition accuracy figure.

## Data safety and crash recovery

The local 0.4.0 source includes an opt-in **Compare with existing destination music** switch on Home. It indexes existing
destination files even in an empty profile, then shows incoming and existing files, recording evidence, album context,
encoding details and a conservative quality recommendation. Choose **Keep existing**, **Use incoming**, **Keep both** or
**Review later**, then confirm the resulting plan. Destination-internal duplicates are reported separately without cleanup.
The published 0.3.1 downloads do not contain this feature.

Exact bytes and identical decoded audio can establish duplicates within one album occurrence. Cross-encoding comparisons
combine full acoustic fingerprints, duration, recording identifiers and version evidence. Approximate matches never cause
automatic replacement; uncertain same-album cases wait for review. Different album occurrences and recording variants stay
separate. A FLAC container, nominal bitrate or large file does not prove a better source. Unverified FLAC ancestry remains
insufficient evidence. Controlled-reference comparisons validate the comparison mechanics, not general perceptual quality.

**Use incoming** requires an explicit choice and a second confirmation. The incoming file is copied, flushed and verified
before the old destination is moved into a sibling `.<destination-name>-meloshelf-recovery` folder. The selected file keeps
its own tags and decisions; the previous file and its decisions remain recoverable. Resume continues the confirmed journal
after interruption. **Keep existing** and **Review later** retain the source and list it in the result; no source cleanup
is performed automatically. FFmpeg and Chromaprint must be installed separately for decoded-audio and acoustic evidence.

- **Moves are verified.** On one drive a file is renamed to a temporary name next to its destination. Across drives it is
  transferred to a temporary name, flushed and compared by size and SHA-256. The original is removed only after the
  destination matches the journal and the original still has its recorded hash.
- **Nothing is overwritten.** A name collision gets ` (2)`, ` (3)` and so on. A locked or read-only original stays where it
  is and the reason is recorded.
- **Interruptions are safe.** If MeloShelf is stopped mid-move, the next run settles the interrupted file before planning,
  so no file is duplicated or lost. A run that stopped shows **Resume** on the Home screen. Closing the control window
  while a move is running asks for confirmation first.
- **No delete mode.** MeloShelf never deletes music.
- **Your data stays local.** The library database is `%USERPROFILE%\.meloshelf\library.sqlite3` and logs are in
  `%LOCALAPPDATA%\MeloShelf`. Uninstalling keeps both and never touches your music. API keys are kept in the Windows
  Credential Manager. The local service listens on `127.0.0.1` only and checks the `Host` and `Origin` headers, and
  state-changing requests need a per-session token.

## Advanced configuration

| Setting | Environment variable | Default |
| --- | --- | --- |
| AcoustID key | `MELOSHELF_ACOUSTID_KEY` | Credential store, then the variable |
| MusicBrainz contact | `MELOSHELF_MUSICBRAINZ_USER_AGENT` | None |
| Chromaprint location | `MELOSHELF_FPCALC` | Search the `PATH` and common folders |

A value saved in MeloShelf takes precedence over the environment variable. Command-line options:

| Option | Effect |
| --- | --- |
| `--no-browser` | Run an explicit headless diagnostic service |
| `--port N` | Use a fixed loopback port |
| `--db PATH` | Use another library file |

Automatic approval of a recognized recording needs a score of at least 80 by default, one independent matching signal,
and no contradicting tag or duration. In Settings, **How sure must MeloShelf be** offers three steps: Very sure (90),
Sure (80, the default) and Fairly sure (70). Approval confirms the recording only and never chooses an album edition.
The score is a ranking heuristic, not a probability.

## Build from source

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev,desktop]"
.\.venv\Scripts\python.exe -m pytest -q
```

The test suite uses mocked providers. Live tests are skipped and report the prerequisite they need.

To build the Windows application, run `packaging\build.ps1` from the repository root. It creates a PyInstaller one-folder
application and, when Inno Setup 6 is installed, a per-user installer. Everything is built in a folder outside the repository
(`F:\_meloshelf_build` by default, or the folder named in `MELOSHELF_BUILD_DIR`).

```
src/meloshelf/    application source (domain, application, infrastructure, web interface)
tests/            automated tests
packaging/        PyInstaller spec, Inno Setup script, icon and build script
scripts/          asset build and translation review tools
Assets/           logo and README screenshots
```

Commits follow Conventional Commits, and the branches are `main`, `dev`, `test`, `bug` and `qa`.

## Known limitations

- Only Windows 11 on 64-bit hardware has been tested.
- The installer and the executable are not code-signed.
- Chromaprint is not bundled. You install it yourself.
- The seven non-English interface languages are machine drafts that native speakers have not reviewed. The newest labels (photo
  controls, suggestion details, the cover-writing switch) are still in English in those languages.
- Recognition accuracy has not been measured against human-labelled data.
- The review folder name `Songs to check` is fixed in English, so it never changes with the interface language.
- Several artists in one tag are split reliably only on commas, semicolons, `feat.`, `&`-style joiners and, between
  multi-word names, the ID3 slash. A hyphen-joined credit stays whole and can be merged later.
- The page requests its fonts from Google Fonts and falls back to system fonts when offline.
- Duplicate review is available in local 0.4.0 candidates. Uncertain matches require review and quality superiority
  often remains unproven without source provenance. Recognition accuracy still needs human-labelled natural recordings.
- Track, disc, date, album artist and ISRC are filled in only for songs recognised by sound whose album sits on a single release;
  songs whose album has several editions get nothing until you confirm one. At most 300 new release lookups run per organize run.

## License and third-party acknowledgements

MeloShelf's original source code is free software under the **GNU General Public License, version 2 or (at your option) any
later version** (GPL-2.0-or-later). The full text is in [LICENSE](LICENSE). The program comes with no warranty, as the licence
explains.

Copyright (C) 2026 Joy Daniel.

**Name and logo.** The names "MeloShelf" and "MeloShelf Soundwave", the logo and the screenshots in `Assets/` are the author's
branding. The software licence does not grant any right to use them, and no trademark licence is given. You may use the name
to refer to this project truthfully (for example to say that a fork is based on MeloShelf), but a modified version should
not present itself as the official MeloShelf or reuse the logo.

**Windows binaries and source.** The installer and the portable ZIP bundle `mutagen` (GPL-2.0-or-later) and other components
listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md), each under its own licence. The corresponding source for the
exact binaries is the tag [v0.3.1](https://github.com/Danieljucke/MeloShelf/tree/v0.3.1), together with the build script in
`packaging/` and the dependency versions in the notices. The licence texts are included in the application's `licenses` folder and in the
`dist-info` folders next to the executable.

Data and images come from AcoustID, MusicBrainz, the Cover Art Archive, Wikimedia Commons and, optionally, Fanart.tv and
TheAudioDB. Each remains subject to its own terms. The interface icons are from [Lucide](https://lucide.dev). Chromaprint is
not included.
