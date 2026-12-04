# Duplicate detection and reviewed merging

On Home, enable **Compare with existing destination music** before opening the organization preview.
MeloShelf indexes existing destination audio non-destructively, including when its application database starts empty.
Indexing creates local evidence/records; it does not reorganize those existing files.

## Evidence and limits

Whole-file SHA-256 identifies byte-for-byte equality. When the tools and evidence are available, decoded-audio hashes,
sample rate/channel agreement, acoustic fingerprints, duration, tags, verified recording IDs and controlled provenance
can help compare different encodings. FFmpeg is discovered on PATH for local decode/hash evidence; fpcalc supplies acoustic evidence.
If tools or evidence are absent, the comparison can remain unresolved rather than assuming a match.

A confirmed comparison is different from an approximate acoustic candidate. An approximate fingerprint match cannot automatically authorize replacement.
The implementation does not make an A–B–C chain sufficient when the actual A–C evidence is inadequate.
Recording identity, album occurrence and quality superiority are separate questions.

The same recording can legitimately occur on an album, a compilation or a deluxe edition. Distinct album occurrences are preserved by default.
Clean/explicit, radio edits, instrumentals, acoustic, remastered, sped-up, live and remix versions remain distinct when their actual evidence differs.
Conflicting versions or identities are protected instead of being merged from their names alone.

## Quality recommendations

A recommendation needs adequate evidence and does not approve an action. Container, size, nominal bitrate, FLAC/WAV extension and tags alone
cannot prove original lossless ancestry or general perceptual superiority. An unknown library FLAC therefore remains **insufficient evidence**
for a claimed original-lossless upgrade. A lossy-to-FLAC conversion is not promoted into verified lossless provenance.

Qualification used an explicitly generated PCM master, direct lossless/lossy derivatives and a documented lossy-derived FLAC.
Those controls demonstrate the comparison/replacement mechanics. They do not establish a natural-library false-positive rate,
the correctness of every real-recording match, or general audible superiority.

## Four review decisions

| Choice | Effect after the applicable review/confirmation |
|---|---|
| **Keep existing** | Retain the destination copy and leave the skipped incoming duplicate source untouched. |
| **Use incoming** | Propose replacing that existing occurrence with the incoming copy; preserve the prior file in recovery storage. |
| **Keep both** | Preserve both copies through collision-safe handling. |
| **Review later** | Defer the source and leave it in place. |

Review the displayed incoming/existing paths, tags, playback and evidence. **Next** opens the final plan summary;
only **Move my files** confirms the reviewed plan. A recommendation or default selection alone is not replacement authorization.
Some actions may be unavailable when their preconditions are not met. A changed file invalidates stale evidence/decisions.

The result separately reports moved files, replacements, retained duplicate sources, deferred sources and failures.
Skipped sources have not moved. A later cleanup must be a separately reviewed action; there is no automatic source deletion or destination-internal cleanup.
The number of files remaining in Incoming is therefore not necessarily a failed merge.

## Recovery and repeating a merge

Reviewed replacements use persistent journal boundaries, verified staging and retained prior bytes, including across drives.
An interruption is reconciled using the same profile's journal. Recovery may need the original destination to be connected and writable.
Do not manually remove its recovery area or temporary files while work is unresolved. A recovery copy is not a general one-click Undo promise.

Repeating a completed merge reuses applicable evidence and completed state rather than moving already-completed files again.
Changed inputs, metadata, paths or available tools can require fresh evidence and review; idempotence does not mean every future run ignores changes.
The installed qualification covered disposable music copies and controlled replacement/recovery cases; no original-library transfer was performed.

[Illustrated workflow](../README.md#how-it-works) · [File safety and storage](FILE_SAFETY.md) · [Recognition and metadata](RECOGNITION_AND_METADATA.md)
