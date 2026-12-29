# Codex Project Map

This file is written for Codex agents. Read it before editing the project.

## Current Version

- Checkpoint 48 uses oled_app/data/measurement_profile.json only when local and migrated settings are absent. Real TH1992 on 192.168.22.209:45454 is selected.

- Checkpoint 47 displays desktop startup errors and logs tracebacks when possible.

- Checkpoint 46 adds TH1992 USBTMC via PyVISA and system VISA. Use USBTMC or an explicit USB INSTR resource.

- Current app version: `v2.0.1-beta`
- Checkpoint 45 retries only the interrupted spectrum point on TH1992 I/O failure after confirmed shutdown and operator approval. The existing spectrum decision endpoint handles point_retry.
- Checkpoint 44 adds IVL J/L mode using per-point current density and calibrated luminance. The IVL smoke test compares both fields with the workbook.
- Checkpoint 43 draws new IVL points individually between polls using `v2_frontend/src/ivlPlayback.ts`.
- Checkpoint 42 resets IVL point counts per pixel attempt and sorts series by deposition date, newest first. The date header reverses the order.
- Checkpoint 40 waits for contact changes between real IVL pixels, separates TH1992 compliance from burnout and updates the live chart incrementally.
- Checkpoint 39: Settings and IVL use decimal.ts for comma and dot input.
- Python source of truth: `APP_VERSION` in `oled_app/constants.py`
- Human changelog: `CHANGELOG.md`
- Version archive: `docs/versions/`
- Structured manifest: `docs/project_manifest.json`

Checkpoint 31 configures Tonghui TH1992 with individual SCPI commands and
validates each channel's source settings before enabling outputs.
Checkpoint 32 uses source voltage autorange and sense current autorange
for TH1992 voltage sourcing. Numeric replies include command context on failure.
Checkpoint 33 polls output state after switching. A COM8 diagnostic confirmed
delayed enable readback on both channels, paired V/I at a 0 V setpoint, and shutdown.
Checkpoint 34 validates Ossila via read-only range queries before configuring it.
Build Xtralien commands one channel at a time because its dotted accessors mutate shared selection.
Confirmed Ossila devices that reject OSR reads keep their current ADC speed.
Checkpoint 35 assembles fragmented TH1992 replies with a five-second measurement
deadline and verifies shutdown on a fresh connection after a reply times out.
Checkpoint 36 reads buffered TH1992 USB replies in chunks and verifies shutdown
on a fresh connection after a failed write.
Both IVL entrypoints retain a bounded TH1992 trace next to the raw CSV only
when acquisition raises an exception.
Checkpoint 37 flags voltage collapse, a current jump to compliance, and
loss of light as a potential IVL breakdown. The terminal sample is marked
in raw CSV and excluded from plots. Both entrypoints use the existing
burnout confirmation cycles.
Checkpoint 38 provides operator retry for a TH1992 I/O failure after
confirmed shutdown. It repeats only the interrupted IVL cycle and replaces
its CSV rows on success.

The active prerelease is `v2.0.1-beta`. The v2 migration began with
`v2.0.0-alpha`, based on stable `v1.9.1`. Advance the version only at the
user's request. Stage 0
is recorded in `docs/v2_functional_parity_checklist.md`; Stage 1's tested
FastAPI/React/WebView2 onedir prototype and Stage 2's simulator-first
SMU/spectrometer WebSocket PoC are in `oled_v2_app.py`, `oled_v2/`,
`v2_frontend/`, and `packaging/`. Stage 3's shared tokens, React components,
reference series screen, table/status/dialog patterns, and chart palette are in
`v2_frontend/src/design-system/`. Stage 4's working series API bridge is in
`oled_v2/series_service.py`, and its create/open/edit/map/table/history/thumbnail/
queue interface is in `v2_frontend/src/SeriesWorkspace.tsx`. Series metadata
supports red/green/blue/white LED colors, a fixed `2 1 / 3 4` quarter layout,
quarter, selectable top/bottom or left/right half, and whole-substrate scopes.
Each combined scope has one shared name prefix and one spectral calibration.
Real hardware validation remains pending
but does not block Stage 5 software work. Stage 5 now has a simulator IVL screen in `oled_v2/ivl.py` and `v2_frontend/src/IvlWorkspace.tsx`,
with validated parameters, backend snapshots, safe shutdown and CSV/XLSX.
It supports selected-series-pixel journaling/thumbnail/calibration, multiple cycles,
burnout confirmation, recoverable manual opening decisions and an automatic
full-series queue from a selected pixel. The backend persists queue progress,
can skip known NONWORKING/BURNED pixels, and handles NO_CONTACT with same-pixel
retry, current-substrate skip or normal continuation. Series mutations are
guarded while IVL is active. Checkpoint 13 adds a backend-owned single-pixel
simulator spectrum in `oled_v2/spectrum.py` and
`v2_frontend/src/SpectrumWorkspace.tsx`: manual or journal opening-voltage start,
compatible T_int optimization previews, current checks, safe shutdown, raw
CSV/XLSX and series journaling. Checkpoint 14 extends it with substrate and
marked-pixel queues, confirmation before every pixel, recoverable `NO_CONTACT`,
keep/delete decisions for rejected data and same-quarter replacement. Stability
arrives in checkpoint 15 through `oled_v2/stability.py` and
`v2_frontend/src/StabilityWorkspace.tsx`: current/voltage control, mutable live
setpoint, IVL-derived or manual start, compatible files, safe shutdown and
series journaling. Use `--ivl-smoke`, `--spectrum-smoke` and
`--stability-smoke` to verify these slices in source and onedir builds.
Checkpoint 16 starts Stage 6 in `oled_v2/camera.py` and
`v2_frontend/src/CameraWorkspace.tsx`: the backend owns the Raspberry Pi
camera connection, service status, remote-file list and cancellable LiveView;
`--camera-smoke` verifies this lifecycle without physical hardware. Checkpoint
17 adds dynamic JPEG/exposure controls, centered crop preferences, preview and
full-photo capture, verified download and explicit or post-download remote
deletion. Checkpoint 18 adds dynamic Canon video controls, backend-owned MP4
recording, live preview during recording, verified download, optional remote
cleanup and automatic finalization before disconnect. Checkpoint 19 adds a selected-series-pixel
camera mode for IVL or stability: compatible numbered `04_CAMERA` sessions,
stable media names, shared photo/video folders and `CAMERA_IVL` /
`CAMERA_STABILITY` journal history. Checkpoint 20 adds backend-owned guided IVL
and stability orchestration with before/after photos, video, recoverable
operator confirmations, five-second stability post-roll, JSON/CSV clock
sidecars and an optional unchanged-source telemetry-video copy. Stage 6 is now
software-complete for simulator-first checks; Raspberry Pi/Canon validation is
still pending. Checkpoint 21 starts Stage 7 with validated settings APIs and
`v2_frontend/src/SettingsWorkspace.tsx`: the existing `oled_app_settings.json`
is loaded and atomically saved, cancel does not write, Canon dynamic controls
are preserved, and saved measurement values feed the next IVL, spectrum and
stability defaults.
Checkpoint 22 adds `oled_v2/report.py` and
`v2_frontend/src/ReportWorkspace.tsx`: full, IVL-only and spectra-only reports
reuse the existing Origin/diagnostic-XLSX builder with dates, excluded
quarters, series-scope grouping, selected spectral pixels and common or
per-pixel voltage grids. Generation is backend-owned and recoverable in the UI.
Checkpoint 23 adds `oled_v2/recalculation.py` and
`v2_frontend/src/RecalculationWorkspace.tsx`: selected configured scopes can
create separate CIE/BPW34 recalculation workbooks and replace or reuse their
stored calibration, while an explicitly confirmed background operation updates
existing IVL, spectrum and stability luminance workbooks and restores missing
raw CSV. Use `--recalculation-smoke` to verify both operations.
Checkpoint 24 adds `oled_v2/diagnostics.py` and
`v2_frontend/src/DiagnosticsWorkspace.tsx`: the passive diagnostics page shows
runtime, hardware, camera, paths, background operations and sanitized recent
errors, and produces a copyable summary without desktop-session secrets. Use
`--diagnostics-smoke` to verify the packaged endpoint. Stage 7 is
software-complete pending real-series, OriginPro and hardware validation.
Checkpoint 25 starts Stage 8: packaged defaults and settings now live under
`%LOCALAPPDATA%\OLED Measurement App`, portable settings are migrated once
without overwrite, and the launcher detects a missing WebView2 Runtime before
opening the desktop window. Use `--packaging-smoke` to verify writable storage,
bundle isolation and the installed Runtime.
By the user's decision, a Windows installer and digital signing are deferred;
do not implement them unless the user explicitly returns to that task. The
current distributable remains the tested PyInstaller `onedir` folder. Continue
with functional-parity acceptance in the packaged application, including old
series, simulator UI flows, DPI/system dialogs, and later real hardware and
OriginPro validation.
Checkpoint 26 starts Stage 9 acceptance with `--legacy-series-smoke`: a
temporary stable-v1.9.1 series is discovered and opened through the packaged
authenticated API while its config, IVL result, measurement history, pixel
status and an unknown operator worksheet are verified intact. The automated
contract is accepted; a read-only/manual pass on representative user series is
still required before full parity is marked complete.
Checkpoint 27 restores the legacy holder-map appearance in the v2 series
workspace: a full-width white map above the table, physical L-shaped substrate
groups in quarters `2 1 / 3 4`, deposition dates above, substrate IDs below,
legacy status colors and selectable pixels in `1 2 / 4 3` order.
Checkpoint 28 adds a delayed, viewport-bounded IVL hover/focus preview in
`v2_frontend/src/HolderPixelPreview.tsx`, with cancellation and per-series
image caching. Missing/stale thumbnails are rendered on request in the API
worker without holding the active-series lock.
Checkpoint 29 fixes report-screen crashes when toggling excluded quarters,
selecting spectral pixels or editing per-pixel voltage grids: React event values
are captured synchronously before deferred state updates.
Checkpoint 30 connects Ossila and Tonghui TH1992 to the Tkinter and v2 IVL,
spectrum and stability entrypoints. The shared SCPI driver supports USB CDC
and TCP, with CH1 for OLED and CH2 for the photodiode. IVL shows and exports
measured point intervals, dI/dV and dV/dI. Physical instrument validation is pending.
Current progress is in
`docs/v2_migration_status.md`. The modular Tkinter launcher remains the default
application until v2 passes the full parity and hardware checklist.

## Main Entry Points

- Modular application launcher: `oled_modular_app.py`
- Reference application: `oled_measurement_app_v2_5.py`
- Modular package: `oled_app/`
- Isolated v2 launcher: `oled_v2_app.py`
- v2 backend/desktop package: `oled_v2/`
- v2 React/Vite source: `v2_frontend/`
- v2 onedir build: `scripts/build_v2_alpha.ps1`
- v2 status/smoke: `python oled_v2_app.py --status`,
  `python oled_v2_app.py --backend-smoke`, and
  `python oled_v2_app.py --poc-smoke` / `--series-smoke` /
  `--report-smoke` / `--recalculation-smoke` / `--diagnostics-smoke` /
  `--packaging-smoke`
- v2 Stage 2 coordinator: `oled_v2/poc.py`
- v2 Stage 3 design system: `v2_frontend/src/design-system/`
- v2 Stage 4 series bridge: `oled_v2/series_service.py`
- v2 Stage 4 series workspace: `v2_frontend/src/SeriesWorkspace.tsx`
- v2 Stage 5 spectrum controller: `oled_v2/spectrum.py`
- v2 Stage 5 spectrum workspace: `v2_frontend/src/SpectrumWorkspace.tsx`
- v2 Stage 5 stability controller: `oled_v2/stability.py`
- v2 Stage 5 stability workspace: `v2_frontend/src/StabilityWorkspace.tsx`
- v2 Stage 6 free-camera controller: `oled_v2/camera.py`
- v2 guided series-camera workflow: `oled_v2/camera_workflow.py`
- v2 Stage 6 camera workspace: `v2_frontend/src/CameraWorkspace.tsx`
- v2 Stage 7 settings service: `oled_v2/settings_service.py`
- v2 Stage 7 settings workspace: `v2_frontend/src/SettingsWorkspace.tsx`
- v2 Stage 7 report service: `oled_v2/report.py`
- v2 Stage 7 report workspace: `v2_frontend/src/ReportWorkspace.tsx`
- v2 Stage 7 recalculation service: `oled_v2/recalculation.py`
- v2 Stage 7 recalculation workspace: `v2_frontend/src/RecalculationWorkspace.tsx`
- v2 Stage 7 diagnostics service: `oled_v2/diagnostics.py`
- v2 Stage 7 diagnostics workspace: `v2_frontend/src/DiagnosticsWorkspace.tsx`
- v2 implementation plan: `docs/v2_interface_plan.md`
- v2 migration status: `docs/v2_migration_status.md`
- v1.9.1 → v2 parity checklist: `docs/v2_functional_parity_checklist.md`
- Status-only smoke check: `python oled_modular_app.py --status`
- GUI framework: `tkinter` / `ttk`
- Excel output and journals: `openpyxl`
- Real hardware modules are imported lazily: `xtralien`, `seabreeze`
- Built-in simulator is in the same Python file and can run without hardware.
- Shared constants, settings defaults, settings I/O, and common utility helpers now live in `oled_app/constants.py`, `oled_app/settings.py`, and `oled_app/utils.py`.
- Series creation, quarter metadata/naming, journal handling, measurement paths, status colors, and holder layout now live under `oled_app/series/`.
- Hardware probing, Ossila auto-COM, simulator module installation, SMU shutdown helper, and spectrometer discovery now live under `oled_app/hardware/`.
- The desktop camera HTTP client lives in `oled_app/camera/client.py`; synchronized stability-video rendering lives in `oled_app/camera/telemetry_video.py`; free and series-bound workflows live in `oled_app/gui/camera_window.py`.
- The Raspberry Pi FastAPI service, dynamic gPhoto2 JPEG-quality and exposure-control discovery, FFmpeg video profiles, verified-download deletion API, example config, systemd unit for Linux user `user`, and setup guide live under `raspberry_camera_service/`.
- The camera-dependent photo/video quality design and implementation notes live in `docs/camera_quality_research.md`.
- Origin report preparation now lives in `oled_app/reports/origin_report.py`; `scripts/build_report_origin_workbook.py` is a CLI wrapper.
- IVL / ВАЯХ measurement workflow now lives in `oled_app/measurements/ivl.py` for the modular application.
- Raw CSV measurement helpers now live in `oled_app/measurements/raw_io.py`; IVL, Spectrum, and Stability post-processing live in `oled_app/processing/ivl_results.py`, `oled_app/processing/spectrum_results.py`, and `oled_app/processing/stability_results.py`.
- On-demand CIE/BPW34 recalculation lives in `oled_app/processing/spectral_calibration.py`; it must write `SPECTRAL_RECALC_*.xlsx` and must not modify the source spectrum workbook.
- Existing-series luminance migration lives in `oled_app/processing/luminance_recalculation.py`; IVL thumbnails live in `oled_app/processing/ivl_preview.py`. The Tk series menu must not hydrate or parse measurement workbooks on the UI thread: explicit thumbnail refresh, missing hover previews, and legacy spectrum metrics run in background workers.
- Spectrum measurement workflow now lives in `oled_app/measurements/spectrum.py` for the modular application.
- Stability measurement workflow now lives in `oled_app/measurements/stability.py` for the modular application.
- Shared Tk helpers, including Windows DPI awareness, screen-bounded geometry and scrollable containers, live in `oled_app/gui/widgets.py`; measurement progress windows live in `oled_app/gui/progress.py`.
- The modular GUI shell, start screen, series measurement menu, settings window, camera window, IVL window, spectrum window, dynamic stability window, and report window now live under `oled_app/gui/`.

During modularization, do not edit `oled_measurement_app_v2_5.py` unless the user explicitly asks to change the reference app. Build and wire new behavior through `oled_modular_app.py` and `oled_app/`.

## Measurement Workflows

- IVL / ВАЯХ: modular workflow is in `oled_app/measurements/ivl.py` and the modular GUI window is in `oled_app/gui/ivl_window.py`; it writes raw CSV during measurement and builds the compatible final XLSX through `oled_app/processing/ivl_results.py`. `WORKING` requires a configurable sustained photodiode threshold crossing independently from opening-voltage confirmation; series mode can skip journal `NONWORKING`/`BURNED` pixels and rebuilds its remaining queue after an arbitrary pixel selection. The reference GUI still uses `oled_measurement_app_v2_5.py`.
- Spectrum: modular workflow is in `oled_app/measurements/spectrum.py` and the modular GUI window is in `oled_app/gui/spectrum_window.py`; it previews integration-time trials, supports safe stopping, writes raw summary/spectra CSV during measurement, builds the compatible final XLSX through `oled_app/processing/spectrum_results.py`, prioritizes pixels marked in the journal, and can capture a substrate from an arbitrary starting pixel or only its marked pixels. Spectral sensitivity correction is never automatic and is launched separately from the series menu. It selects one spectrum per configured quarter/half/substrate scope, assigns the calibration to every quarter in that scope, and clamps a voltage-linear coefficient below opening voltage to its opening-voltage value.
- Stability: modular workflow is in `oled_app/measurements/stability.py` and the modular GUI window is in `oled_app/gui/stability_window.py`; it supports mutable constant-current feedback and immediate constant-voltage targets and records both target and applied values in raw CSV/XLSX.
- Report: report builder logic is in `oled_app/reports/origin_report.py`, and the modular GUI window is in `oled_app/gui/report_window.py`; it runs `scripts/build_report_origin_workbook.py` for full, IVL-only, or spectra-only Origin `.opju` reports, supports excluding holder quarters 1–4 from every section, lets the operator keep quarters separate or group them by series scope, and uses one selected substrate and spectrum pixel per resulting report group plus selectable voltage grids when spectra are included.
- Series journal: `series_journal.xlsx` inside each series folder.

Generated measurement data belongs in `OLED_series/` and must not be committed.

## Version And Release Workflow

For a normal release:

1. Bump `APP_VERSION`.
2. Update `README.md`, `PROJECT_OVERVIEW.md`, `CODEX_PROJECT.md`, and `docs/project_manifest.json`.
3. Add a top entry to `CHANGELOG.md`.
4. Add `docs/versions/vX.Y.Z.md`.
5. Run focused checks.
6. Commit and push.
7. Create and push tag `vX.Y.Z`.
8. Create GitHub Release:

```powershell
.\env\Scripts\python.exe .\scripts\create_github_release.py vX.Y.Z
```

The release script uses `gh` when available, otherwise GitHub REST API with `GITHUB_TOKEN` or `GH_TOKEN`.

Publish the first `v2.0.1-beta` checkpoint with a new tag and mark the
GitHub Release as a prerelease:

```powershell
.\env\Scripts\python.exe .\scripts\create_github_release.py v2.0.1-beta --prerelease --latest false
```

Run every network publication command outside the restricted Codex sandbox: `gh auth status`, branch and tag pushes, and GitHub Release creation or editing. From Codex, request unsandboxed/escalated execution so the process can use the real `%APPDATA%`, Windows Credential Manager, and keyring. A failed authentication check inside the sandbox is not authoritative; repeat it outside the sandbox before asking the user to log in again.

## Local Git Notes

The repository may use `.git-local` instead of a normal `.git` directory. If Git cannot find the repo, set:

```powershell
$env:GIT_DIR = ".git-local"
$env:GIT_WORK_TREE = (Get-Location).Path
```

Prefer Git for Windows (`C:\Program Files\Git\cmd\git.exe`); Visual Studio is not a runtime requirement.

## Do Not Commit

- `OLED_series/`
- `oled_app_settings.json`
- `.venv/`, `env/`
- `__pycache__/`
- `Backup/`
- local IDE/cache files
