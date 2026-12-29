# Flight Nexus for Windows — source

Initial public stable version: 0.28.0. The Windows desktop source includes the cockpit workspace, Epic Arrival, Head Tracker, Voice Command, Flight Assistant, Flight Deck pairing, offline Cargo Organizer, and links to Nexus Hangar and Nexus Beacon.

The first stable installer is distributed as a versioned release package separately from this source tree. The original project code is licensed under the repository LICENSE; third-party packages and assets retain their own licenses and credits.

## Source organization

- `source/app/`: desktop UI, module source, public update and bootstrap logic, provider manifest, and bundled Cargo planner.
- `source/android-secure-test/`: historical folder name retained for the shared local pairing/bridge implementation.
- `source/companion/`: local companion and palette files.
- `tests/`: isolated update, verification, and sidebar tests.
- `final-source-overlays.json`: exact shared source file hashes.
- `source-dependency-assets.json`: original payload dependency and asset inventory, with source/asset dispositions and rights-review markers.

The source tree intentionally does not contain private authentication data, owner-only Serenity assets, compressed runtimes, music libraries, signing keys, or raw stock sound assets. Shared functionality is preserved in the packaged app. Build inputs must be obtained through authorized sources; check their upstream license and exact hash. The current source overlay is not a stand-alone pristine source-to-binary build; it requires the matching runtime and assets in addition to the source. See the release package and [parameterized build recipe](build/build_from_approved_runtime.py) for the matching version. The [first-run launcher](build/LAUNCHER.md) embeds the verified preparation wrapper and uses the public version-specific application/profile layout.

## Local tests

Use a Windows Python environment with Tk and the pinned cryptography dependency. Set `PYTHONPATH` to the `source/app` folder, then run:

```powershell
$env:PYTHONPATH = (Join-Path $PWD 'source/app')
python -B -m unittest discover -s tests -q
```

The tests use mock transports and ephemeral keys; they do not install an update, submit game input, or access private data. Public manifests authenticate the exact artifact, require explicit user consent, and use the pinned stable repository identity. Renew signed release metadata before expiry.

## Rebuilding the Windows wrapper and installer

Provide a matching, rights-cleared runtime/assets ZIP and the full source overlay in the source directory. The build/build_from_approved_runtime.py script accepts the runtime file and SHA-256, source root, final-source-overlays.json, the wrapper template, the Windows C# compiler path and output folder. This creates the preparation executable and updater ZIP. Then run build/build_launcher.ps1 with the verified preparation executable and config digests to compile the outer Setup installer. The build/stable-build-manifest.json file records the verified first release's hashes. The current prep payload is deterministic from exact inputs; legacy compiler output is not asserted bit-reproducible.
