[中文](README.md) | [English](README.en.md)

# Warcraft III 3.0 Trainer · 2.3.0

A Warcraft-style desktop interface for editing units, abilities, items, and resources, with batch editing. Save and restore equipment, talents, and items from 30-slot backpacks for one hero or all selected heroes. Loadouts can be imported and exported. Prepare map definitions, extract saves, search and export custom objects and upgrades, or embed classic HKE menus into map copies for independent in-game use.

## Download and run

Download the EXE from the [website](https://twomengxi.xyz/trainer/?lang=en) or [GitHub Release](https://github.com/dc114154qq/war3-reforged-trainer/releases/tag/v2.3.0). Enter a map, select a unit and connect.

Open Elephant → Agua’s tools to save unit or building stats and bind a production building or buildings to upgrade. Nearby new units of the same type may also match.

Classic actions include hidden auras and passives. Ashen Verdict currently requires Warcraft 3.0.1.24371 with local files enabled. Move the cursor onto the map within three seconds of clicking.

Click Update in the top bar to verify and install the new release in place. The trainer restarts at the original path, so existing shortcuts work. Check the version inside the app, as the filename may still show an older number.

In Selected Unit or Batch Edit, find Attack 2 base interval/cooldown under Attack and enter a value in seconds. If weapon 2 is configured but disabled, the new cooldown applies when the game enables it.

Windows 10/11 x64. No Python, Node.js or separate frontend server is needed. Startup offers Microsoft WebView2 setup when it is missing or outdated; installation requires Internet access.

For a blank or black window, use the safe-render launcher included in the download ZIP. Startup failures display a native error dialog with the log path. Logs normally live in `%LOCALAPPDATA%\War3Trainer\log\desktop-startup-*.log` and include the trainer version, EXE checksum, WebView2 version and interface errors. Attach the trainer operation log when a game action fails. A failed Alt+P request no longer blocks later presses; each new request reads the current target again. The hero skill catalog includes the Forsaken Paladin and its four abilities.

HKE injection preserves old map object definitions. An incomplete auxiliary object catalogue no longer blocks injection; details are recorded in the processing log.

ID search and custom map data can add items or abilities, create units, and set upgrades. Unit creation starts after a three-second countdown; move the cursor into the game view. Upgrade levels default to the catalogue maximum and remain editable.

Switching sections retains catalogue position, search, and filters. Global hotkey settings, common inputs, file paths, and chapter order are saved. Drag the top chapters to reorder them. Restore the default order from the system menu.

## Code layout

| Change | Entry point |
| --- | --- |
| Build identification, profile validation and session ownership | `war3_adapter/profile.py`, `session.py`, `capabilities.py` |
| Known profiles and automatic discovery | `profiles/`, `war3_adapter/discovery/resolver.py` |
| Build-specific implementations and runtime readers | `war3_adapter/implementations.py`, `registry.py`, `providers/`, `runtime/` |
| Game operations | `war3_operations.py` registers operations, `war3_protocols/` encodes and decodes them, and `war3_engine_24268.py` dispatches them |
| Unit, equipment and batch workflows | `war3_services/` behind the existing `war3_backend.py` interface |
| Offline maps and campaigns | `war3_maps/` handles MPQ, object data and JASS. The catalogue and patch workflows live in `war3_services/` |
| Desktop UI | `war3_web_gui.py` launches the app. `war3_desktop_bridge.py` connects it to `frontend/` |

To use the adapter separately, keep `war3_adapter/` next to `profiles/` and install the build dependencies. Import `ProfileCatalog`, `GameAdapter` or `GameSession` from `war3_adapter`. Known builds match by fingerprint. Discovery loads on demand. Services supply the field selection for batch requests. The retained legacy import paths share the same session and caches as the new modules.

## Build from source

Use Windows x64, Python 3.12, Node.js 22, Clang and Visual Studio C++ build tools with the Windows SDK. Run the commands in an x64 Developer PowerShell. The builder verifies the pinned dependencies and compiles the bridge when the existing binary lacks grouped inventory and ability inspection.

```powershell
python -m pip install -r requirements-build.txt
python tools/prepare_build_baseline_230.py
npm ci --prefix frontend
npm run build --prefix frontend
python tools/build_modern_release_230.py
python tools/build_modern_release_230.py --verify-only
```

Output: `dist-2.3.0-modern-verified/<hash-prefix>/War3ReforgedTrainer-v2.3.0-Web.exe`.

[Validation](docs/VALIDATION.json)
