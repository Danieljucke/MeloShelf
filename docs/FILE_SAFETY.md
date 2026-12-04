# File safety, recovery and local data

MeloShelf is a mover, not a backup utility for your audio. A confirmed move removes the original source only after the required checks succeed.
Use disposable copies first and keep an independent audio backup. No software can guarantee recovery from every hardware, filesystem or power failure.

## What is checked before moving

The source and destination cannot be equal or nested in either direction. Plans use Windows-safe names, Unicode normalization,
case-insensitive collision comparison and a conservative path-length budget. Ordinary unrelated collisions receive numbered suffixes such as ` (2)`;
they are not permission to overwrite another song. Symlinks are excluded by the scanner. Locked, changed or inaccessible files can be refused and reported.

On one volume, the ordinary move path can rename into a temporary destination-side name. Across volumes, it transfers into a temporary name,
flushes the data and compares size/hash before publication. The journal records the file state and expected SHA-256.
Final publication uses collision-safe handling; source removal requires the destination to be verified and the source to still match its recorded identity/hash.
If a file cannot be verified, the operation reports the problem and retains recoverable state rather than claiming completion.

Files with an approved identity may receive intended metadata on the organized copy. Verification accounts for that controlled write;
it is not a promise that an intentionally retagged output has the same whole-file hash as its earlier input.
Uncertain provider metadata is not permission to overwrite tags or choose an edition. [Recognition and metadata](RECOGNITION_AND_METADATA.md)
explains which facts can be used. The database also binds path-specific decisions to file instances so a replacement does not inherit stale human facts merely from its path.

## Duplicate replacement is a separate reviewed operation

Only **Use incoming**, followed by final confirmation, authorizes replacement in a duplicate plan. The journal stages and verifies the selected copy,
retains the previous file in a sibling destination recovery area, and reconciles each file's own identities/decisions.
The recovery directory is distinct from Songs to check and from a profile-backup ZIP. Do not delete it to reclaim space while relying on recovery.
There is no general whole-run Undo interface for duplicate replacements in 0.4.0; retained recovery bytes and the journal support controlled recovery.

**Keep existing** leaves skipped incoming sources untouched. **Review later** also retains the source.
**Keep both** uses collision-safe naming. Destination-internal duplicate groups are reported without silent cleanup.
See [duplicate management](DUPLICATE_MANAGEMENT.md) for evidence and recording/album restrictions.

## If a destination disconnects or work is interrupted

Stop conflicting activity, reconnect the intended drive and reopen the same profile. Let the app reconcile its unresolved journal and use the offered Resume flow.
Do not start a second profile to manipulate the same in-progress audio, manually rename staged files, or delete temporary/recovery files to dismiss a warning.
Disk-full, sharing-lock, permissions and changed-input failures can leave work pending; the result and log identify what needs attention.
A reported failure or retained source must not be counted as a successful move. Previously completed moves remain completed after Stop.

Native close asks before active work is stopped and waits for outstanding operations. These protections were qualified under specific Windows interruption
and sharing-lock scenarios; they are not universal device-failure guarantees. Review-action Undo and collaboration consolidation Undo are narrower features,
not a whole-library restore or general organize-run Undo.

## Profile backups and local storage

Default Windows locations:

| Data | Location |
|---|---|
| Library/profile database | `%USERPROFILE%\.meloshelf\library.sqlite3` |
| Cached assets | `artwork`, `artist-photos`, `album-covers` and `organize-covers` beside the database |
| Default native logs, placement, instance and WebView data | `%LOCALAPPDATA%\MeloShelf` |
| A custom `--db` native session's desktop data | `.desktop` beside that database |
| Secret keys | Windows Credential Manager; optional environment fallbacks are outside the backup |
| UI drafts | Local storage in that native WebView profile; not a substitute for a confirmed database correction |

**Library Backup & Restore** uses SQLite's online backup mechanism, verifies archive checksums and database integrity, and includes cached asset directories.
It excludes music, OS credentials, desktop logs and WebView storage. Backups still contain library metadata and saved paths: treat them as private.
An existing backup archive is not silently overwritten; choose a new filename.

Restore into a new profile is isolated from the current one. Guarded current-profile restore previews counts/schema and verifies the archive hash again,
saves a recovery backup, then stages a startup swap. Active/unresolved file operations block an unsafe restore.
The swap is applied after closing and reopening the app, with rollback handling if it fails. Newer unsupported backup schemas are refused.
Restoring profile records does not move music back or recreate missing audio. Paths may need reconciliation after changing machines/drives.
Uninstalling leaves profile data and music in place; it is not a backup or cleanup action.

The loopback service uses host/origin checks and a per-session token for state changes. Audio is not uploaded to MeloShelf servers,
but provider and font requests still exist: see the [network disclosure](RECOGNITION_AND_METADATA.md#network-and-font-disclosure).
