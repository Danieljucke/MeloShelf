# Advanced configuration and source builds

For normal use, configure recognition in Settings and launch the native application. These options are for diagnostics and development.
Never use a production library for an experimental command or restore. [User guide](USER_GUIDE.md) · [Provider setup](RECOGNITION_AND_METADATA.md)

## Settings and environment precedence

Values saved in the app take priority over their environment fallback. Secret keys use Windows Credential Manager;
environment variables are an alternative when secure storage is unavailable, not a reason to put secrets in scripts or source control.
Environment changes are read by a newly started process. The listening-tool path can be rechecked from Settings without a restart.

| Variable | Purpose and precedence |
|---|---|
| `MELOSHELF_ACOUSTID_KEY` | Your AcoustID application key; the saved secure-store key takes priority. |
| `MELOSHELF_MUSICBRAINZ_USER_AGENT` | Complete MusicBrainz User-Agent/contact fallback; the contact saved in Settings takes priority. |
| `MELOSHELF_FPCALC` | Full fpcalc executable path after the saved Settings path, before PATH/common-directory discovery. |
| `MELOSHELF_FANART_PROJECT_KEY` | Optional Fanart.tv project-key fallback after secure storage. Enabling the source is a separate setting. |
| `MELOSHELF_FANART_CLIENT_KEY` | Optional Fanart.tv personal-key fallback after secure storage. |
| `MELOSHELF_BUILD_DIR` | Workspace used by `packaging/build.ps1`; it is a build option, not the application profile location. |

The source retains a `MELOSHELF_THEAUDIODB_KEY` compatibility hook for its legacy premium-key adapter.
It is not setup guidance for the public 0.4.0 release: TheAudioDB ships disabled under the current provider policy.
No shared test key or unapproved free artist-name service is enabled. See [provider availability](RECOGNITION_AND_METADATA.md#artwork-provider-availability).

## Command-line options

`MeloShelf.exe` normally opens the native WebView2 application. From an installed source environment, `python -m meloshelf` does the same on Windows.

| Option | 0.4.0 behavior |
|---|---|
| `--db PATH` | Select another SQLite profile. Native logs, placement and WebView data for a custom database live in `.desktop` beside that database. |
| `--port N` | Choose a loopback port; `0` selects a random port. Valid range is 0–65535. |
| `--no-browser` | Explicitly run a separate headless local diagnostic service. It does not open a native window and can print diagnostic output. |
| `--desktop` | Accepted by `python -m meloshelf` as an explicit request for the default native mode; not a separate packaged-launcher option. |
| `--debug-webview-port N` | Native launcher diagnostic option, using a port from 1024–65535. From source invoke `python -m meloshelf.launcher`; the top-level module parser does not forward this flag. |

The diagnostic service is not the old browser/floating-panel launcher. A fixed port collision can prevent startup.
Do not run a diagnostic service against a profile already active elsewhere. Remote debugging exposes local inspection capabilities;
use only an isolated test profile and do not enable it for normal users or publish debug endpoints/tokens.
There is no general command-line batch organizer, `--source`/`--dest` transfer interface or automatic duplicate-delete command in 0.4.0.
The internal native-picker switches are implementation details, not a supported automation interface.

Example using disposable data:

```powershell
.\.venv\Scripts\python.exe -m meloshelf --db F:\MeloShelf-Demo\Profile\library.sqlite3
.\.venv\Scripts\python.exe -m meloshelf --no-browser --db F:\MeloShelf-Demo\Diagnostic\library.sqlite3 --port 8765
```

## Build and develop

Python 3.11+ is required. Windows packages use PyInstaller and Inno Setup 6; packaged users do not need Python.
Use the exact source revision recorded in the release manifest, together with the listed dependency versions, when reproducing a build.
Public main and the final release tag must contain the corresponding approved source before publication.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[desktop,dev]"
.\.venv\Scripts\python.exe -m pytest -q
powershell -File packaging\build.ps1
```

The build script defaults to an isolated `F:\_meloshelf_build` directory, or `MELOSHELF_BUILD_DIR`.
It produces a one-folder application and compiles the installer when Inno Setup 6 is available. Keep the entire portable folder together.
It does not itself publish a release. Dependencies are constrained in [pyproject.toml](../pyproject.toml); exact bundled versions and licences
are in [third-party notices](../THIRD_PARTY_NOTICES.md) and the packages' distribution metadata.
The ordinary tests use controlled fixtures/mocked providers; live tests remain gated by their documented prerequisites.

Source layout: `src/meloshelf/` contains domain, application, infrastructure and presentation code; `tests/` contains regression checks;
`packaging/` contains the spec, installer and build script; `scripts/` contains asset/documentation tools; `Assets/` contains branding and screenshots.
The guide callouts are reproducible using the two `scripts/*screenshot_guides.mjs` tools and the versioned coordinate map, with a separate disposable Chromium profile for PNG export.
