"""Stable, machine-readable error codes for the local web API.

Every refusal the web layer sends carries ``code`` (stable, never translated), ``params`` (values the server chose)
and ``error`` (the English sentence, kept for logs and older callers). The page translates ``code`` through the
catalogue key ``err.<code>`` in all eight languages.

Nothing sent to the browser is raw exception text: an unrecognised message becomes ``request_refused``. The
library database path, credentials, file contents and tracebacks never appear in a body.
"""
import re

# code -> English sentence. Placeholders are the parameters listed in PARAMETERS.
MESSAGES = {
    'invalid_json': 'Invalid JSON',
    'token_invalid': 'Invalid session token',
    'origin_not_allowed': 'Origin not allowed',
    'host_not_allowed': 'Host not allowed',
    'not_found': 'Not found',
    'payload_too_large': 'Payload too large',
    'request_refused': 'The request was refused.',
    'library_database_error': 'The library database could not be read or written. Restart MeloShelf and try again.',
    'library_busy': 'The library database is busy: another program is holding it. Close other MeloShelf windows or programs and try again.',
    'invalid_track_status': 'Invalid status',
    'job_id_required': 'job_id is required',
    'path_required': 'path is required',
    'credit_required': 'credit is required',
    'key_required': 'key is required',
    'invalid_range': 'Invalid range',
    'file_not_indexed': 'Not an indexed library file',
    'file_missing': 'The file is no longer on disk',
    'file_not_in_library': 'That file is not in the library',
    'no_proposal': 'No proposal for this file',
    'no_embedded_picture': 'No picture is embedded in this file',
    'album_and_artist_required': 'album and artist are required',
    'no_album_cover': 'No cover applies to this album',
    'artist_id_invalid': 'mb must be a MusicBrainz artist ID',
    'no_artist_photo': 'No photograph for this artist',
    'release_id_invalid': 'Invalid release identifier',
    'no_release_cover': 'No cover is available for this release',
    'paging_not_integer': 'offset and limit must be integers',
    'paging_invalid': 'Invalid paging',
    'limit_out_of_range': 'limit must be 1 to {max}',
    'paging_out_of_range': 'limit must be 1 to {max} and offset 0 or more',
    'correction_event_id_invalid': 'event_id must be an integer',
    'correction_action_invalid': 'action must be merge, keep-separate or undo',
    'group_not_found': 'No correction group with this key in the library',
    'folder_not_found': 'Select an existing folder on this computer',
    'folder_scan_running': 'This folder is already being scanned',
    'job_busy': 'Another job is running. Wait for it to finish, or cancel it.',
    'job_not_running': 'This job is not running.',
    'job_finished': 'This job is already finished.',
    'job_not_resumable': 'This job cannot be resumed.',
    'job_retry_later': 'Failed files can be retried once the job is not running.',
    'nothing_to_identify': 'Nothing left to identify: every indexed file already has a result',
    'identify_limit': 'Limit must be 1–{max}',
    'offline_not_boolean': 'offline must be boolean',
    'acoustid_key_required': 'Save your AcoustID key in Settings or set MELOSHELF_ACOUSTID_KEY, or choose offline mode',
    'threshold_out_of_range': 'Auto-approval threshold must be a whole number from {low} to {high}',
    'setting_unknown': 'Unknown setting: {name}',
    'setting_not_boolean': '{name} must be true or false',
    'contact_invalid': 'The MusicBrainz contact must be an email address such as name@example.org.',
    'fpcalc_path_missing': 'The fpcalc path does not exist: {path}',
    'acoustid_key_invalid': 'The AcoustID key has the wrong length or contains characters that are not allowed.',
    'credential_store_unavailable': 'No secure credential store is available, so the key cannot be saved safely. Set MELOSHELF_ACOUSTID_KEY instead.',
    'config_target_invalid': 'target must be acoustid, musicbrainz or fpcalc',
    'lookup_contact_required': 'Save a MusicBrainz contact in Settings before looking up artists',
    'search_contact_required': 'Save a MusicBrainz contact in Settings before text search, or run offline',
    'metadata_action_invalid': 'Choose approve, reject or revert.',
    'metadata_no_single_replacement': 'There is no single replacement to approve. Review the tracks individually.',
    'qa_label_invalid': 'Choose correct, incorrect or unsure.',
    'qa_text_too_long': '{field} must be text of at most {max} characters.',
    'qa_correct_has_correction': 'A correct label cannot carry a correction.',
    'qa_alternative_invalid': 'The chosen alternative is not one of the candidates for this file.',
    'qa_not_analysed': 'This file has not been analysed, so there is no proposal to judge.',
    'qa_mode_invalid': 'mode must be "preview" or "apply".',
    'qa_import_request_invalid': 'Send csv (text) and mode "preview" or "apply".',
    'qa_overwrite_invalid': 'overwrite must be a list of file paths.',
    'invalid_decision': 'Invalid decision',
    'recording_candidate_required': 'Select an available recording candidate explicitly',
}

# code -> the parameters its English sentence and every translation may use.
PARAMETERS = {code: tuple(re.findall(r'\{([a-z_]+)\}', text)) for code, text in MESSAGES.items()}

# Fixed sentences the server builds from its own state, mapped to codes. An exact match needs no parameters.
_EXACT = {
    'Invalid JSON': 'invalid_json',
    'Invalid session token': 'token_invalid',
    'Origin not allowed': 'origin_not_allowed',
    'Host not allowed': 'host_not_allowed',
    'Not found': 'not_found',
    'Payload too large': 'payload_too_large',
    'Invalid status': 'invalid_track_status',
    'job_id is required': 'job_id_required',
    'path is required': 'path_required',
    'credit is required': 'credit_required',
    'key is required': 'key_required',
    'Invalid range': 'invalid_range',
    'Not an indexed library file': 'file_not_indexed',
    'The file is no longer on disk': 'file_missing',
    'That file is not in the library': 'file_not_in_library',
    'No proposal for this file': 'no_proposal',
    'No picture is embedded in this file': 'no_embedded_picture',
    'album and artist are required': 'album_and_artist_required',
    'No cover applies to this album': 'no_album_cover',
    'mb must be a MusicBrainz artist ID': 'artist_id_invalid',
    'No photograph for this artist': 'no_artist_photo',
    'Invalid release identifier': 'release_id_invalid',
    'No cover is available for this release': 'no_release_cover',
    'offset and limit must be integers': 'paging_not_integer',
    'Invalid paging': 'paging_invalid',
    'event_id must be an integer': 'correction_event_id_invalid',
    'action must be merge, keep-separate or undo': 'correction_action_invalid',
    'No correction group with this key in the library': 'group_not_found',
    'Select an existing folder on this computer': 'folder_not_found',
    'This folder is already being scanned': 'folder_scan_running',
    'Another job is running. Wait for it to finish, or cancel it.': 'job_busy',
    'This job is not running.': 'job_not_running',
    'This job is already finished.': 'job_finished',
    'This job cannot be resumed.': 'job_not_resumable',
    'Failed files can be retried once the job is not running.': 'job_retry_later',
    'Identification is already running.': 'job_busy',
    'offline must be boolean': 'offline_not_boolean',
    'Save your AcoustID key in Settings or set MELOSHELF_ACOUSTID_KEY, or choose offline mode': 'acoustid_key_required',
    'The MusicBrainz contact must be an email address such as name@example.org.': 'contact_invalid',
    'The AcoustID key has the wrong length or contains characters that are not allowed.': 'acoustid_key_invalid',
    'target must be acoustid, musicbrainz or fpcalc': 'config_target_invalid',
    'Save a MusicBrainz contact in Settings before looking up artists': 'lookup_contact_required',
    'Save a MusicBrainz contact in Settings before text search, or run offline': 'search_contact_required',
    'Choose approve, reject or revert.': 'metadata_action_invalid',
    'There is no single replacement to approve. Review the tracks individually.': 'metadata_no_single_replacement',
    'Choose correct, incorrect or unsure.': 'qa_label_invalid',
    'A correct label cannot carry a correction.': 'qa_correct_has_correction',
    'The chosen alternative is not one of the candidates for this file.': 'qa_alternative_invalid',
    'This file has not been analysed, so there is no proposal to judge.': 'qa_not_analysed',
    'mode must be "preview" or "apply".': 'qa_mode_invalid',
    'Send csv (text) and mode "preview" or "apply".': 'qa_import_request_invalid',
    'overwrite must be a list of file paths.': 'qa_overwrite_invalid',
    'Invalid decision': 'invalid_decision',
    'Invalid review decision': 'invalid_decision',
    'Select an available recording candidate explicitly': 'recording_candidate_required',
    'No secure credential store is available, so the key cannot be saved safely. Set MELOSHELF_ACOUSTID_KEY instead.': 'credential_store_unavailable',
}

# Sentences with values in them: a pattern, its code, and how to read the parameters from the match.
_PATTERNS = [
    (re.compile(r'Limit must be 1–(\d+)'), 'identify_limit', lambda m: {'max': int(m.group(1))}),
    (re.compile(r'limit must be 1 to (\d+) and offset 0 or more'), 'paging_out_of_range', lambda m: {'max': int(m.group(1))}),
    (re.compile(r'limit must be 1 to (\d+)'), 'limit_out_of_range', lambda m: {'max': int(m.group(1))}),
    (re.compile(r'Auto-approval threshold must be a whole number from (\d+) to (\d+)'), 'threshold_out_of_range',
     lambda m: {'low': int(m.group(1)), 'high': int(m.group(2))}),
    (re.compile(r'Unknown setting: ([A-Za-z0-9_]+)'), 'setting_unknown', lambda m: {'name': m.group(1)}),
    (re.compile(r'([A-Za-z0-9_]+) must be true or false'), 'setting_not_boolean', lambda m: {'name': m.group(1)}),
    (re.compile(r'The fpcalc path does not exist: (.+)'), 'fpcalc_path_missing', lambda m: {'path': m.group(1)}),
    (re.compile(r'(\w+) must be text of at most (\d+) characters\.'), 'qa_text_too_long',
     lambda m: {'field': m.group(1), 'max': int(m.group(2))}),
]


def body(code: str, **params) -> dict:
    """The response body for a registered code. Unknown codes are a programming error, not a user error."""
    if code not in MESSAGES:
        raise KeyError(f'unregistered error code: {code}')
    missing = set(PARAMETERS[code]) - set(params)
    if missing:
        raise KeyError(f'{code} needs parameters {sorted(missing)}')
    return {'error': MESSAGES[code].format(**params), 'code': code, 'params': {k: params[k] for k in PARAMETERS[code]}}


def from_text(text: str) -> dict:
    """A body for a sentence the server built. Anything not recognised is refused without its text."""
    text = str(text)
    if text in _EXACT:
        return body(_EXACT[text])
    for pattern, code, read in _PATTERNS:
        match = pattern.fullmatch(text)
        if match:
            return body(code, **read(match))
    return body('request_refused')
