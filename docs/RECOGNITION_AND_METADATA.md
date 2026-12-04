# Recognition, metadata, artwork and network requests

MeloShelf preserves reliable file information and treats uncertain provider results as proposals. Recognition scores rank evidence;
they are not calibrated probabilities. No general accuracy figure is claimed.

## Configure recording recognition

1. Install [Chromaprint/fpcalc](https://acoustid.org/chromaprint) yourself. It is not bundled or automatically downloaded.
   Settings can find it on PATH/common Windows locations, or accept its full path in Expert settings. Recheck after installing it.
2. Obtain your own [AcoustID application key](https://acoustid.org/new-application), then save and test it in Settings.
   Windows Credential Manager stores the saved key. Environment fallbacks and exact precedence are in [advanced configuration](ADVANCED_CONFIGURATION.md).
3. Optionally enter a MusicBrainz contact email or supported URL. Release/artist enrichment requires the appropriate configured contact;
   without it those requests are skipped. The separately enabled name-lookup path can use MeloShelf's project URL as its application contact.

Without acoustic setup, songs with reliable tags can still be organized; unknown recordings wait for review.
AcoustID receives a locally computed fingerprint and duration, not your audio bytes. MusicBrainz supplies recording, artist and release data.
Auto-approval needs corroborating evidence and guards against contradictions. **Very sure** maps to 90, **Sure (recommended)** to 80,
and **Fairly sure** to 70 in the current UI. Approval confirms a recording, never arbitrarily chooses an album edition.

## Correct mistakes and preserve metadata

Use [Needs Review](USER_GUIDE.md#needs-review-individual-corrections) to listen and enter the correct title/artist/album.
Filename catalogue lookup is optional. Strong grouped suggestions require matching title/artist, appropriate version evidence and duration agreement within three seconds;
they still await your confirmation. Learned filename order/noise/spelling improves suggestions only, not acoustic provider truth.

Approved recordings can receive release-derived track/disc/date/album-artist/ISRC facts when the release evidence agrees.
Missing facts may be filled on an organized copy; conflicts and unresolved editions remain suggestions.
An uncertain recording, merely text-matched name, or album edition selected by guess is not a valid basis for trusted tag writes.
File-instance binding retires stale path-specific facts when a file changes; a new file at an old path does not automatically inherit the old identity.

## Artwork provider availability

| Source | Public 0.4.0 status and use |
|---|---|
| Embedded/local or user-chosen art | Display according to the user's choice and applicable rights; a local image is not a licence for redistribution. |
| MusicBrainz / Cover Art Archive | Release/album discovery and covers. Ambiguous editions remain suggestions; provider rights still apply. |
| Wikidata / Wikimedia Commons | Existing artist-photo path via a verified identity or exact linked Wikipedia page, with identity, licence, author and display-use checks. |
| Fanart.tv | Optional configured fallback, subject to its terms and project/personal credentials. Images remain display-only. |
| **TheAudioDB** | **Not enabled in the public 0.4.0 release.** Permitted reuse/redistribution of free lookup results is not sufficiently established. |

Both optional-provider switches default off. The source and Expert settings retain a legacy premium-key TheAudioDB adapter;
that compatibility code is not an approved public free-API integration or a grant of reuse rights. This release does not enable or promote it.
No new provider is added by the documentation work. A configured key, matching name or successful image download is not proof of identity or permission.

MeloShelf keeps uncertain associations separate, allows rejection/manual choices where supported, and displays placeholders when it lacks an acceptable image.
Permissible images and provenance are cached locally. Retry/negative-cache rules avoid treating a temporary provider failure as permanent absence,
but rate limits, identities and rights can still leave photos missing. There is no promised coverage percentage.
Accepting a suggested image records a choice; it does not establish new copyright or embedding rights.
Writing covers into organized files is a separate opt-in and only uses eligible confirmed material. Optional fallback-provider images are not automatically embedded.

## Network and font disclosure

The application service binds only to `127.0.0.1`; audio is not uploaded to MeloShelf servers. This does not mean there are no external requests.
Configured recognition, catalogue, artwork and user-opened provider links can contact AcoustID, MusicBrainz, Cover Art Archive,
Wikimedia/Wikidata/Wikipedia or optional Fanart.tv endpoints. Requests can carry fingerprints/duration, artist/album names, identifiers,
search terms and the configured MusicBrainz contact. Local duplicate decoding/hashing itself does not upload audio.

**The packaged 0.4.0 HTML still requests a Google Fonts stylesheet** from `fonts.googleapis.com` for Bricolage Grotesque and Figtree.
This can cause a Google request even though the current Windows layout prefers Segoe UI/system font stacks. Font-file requests, if needed,
can use `fonts.gstatic.com`; browser cache, stylesheet use and connectivity determine what is fetched. These webfonts are not bundled locally.
System fallbacks allow the interface to render without the external fonts. The native first-paint splash uses local branding and system fonts.
Icons and application branding are local assets, not runtime icon-CDN downloads. The old notices' CDN statement applies to the icons only.

An offline recognition run suppresses its online lookup work, and cached permitted pictures can remain available locally.
It does not remove the HTML font stylesheet or turn every possible external navigation into an offline operation.
For a fully disconnected environment, allow for network failures and missing provider results rather than assuming all features are online-independent.

[Local data and backup privacy](FILE_SAFETY.md#profile-backups-and-local-storage) · [Branding and image rights](BRANDING.md)
