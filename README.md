# Flight Nexus SC | Star Citizen Companion

**One cockpit ecosystem for Star Citizen.**

Flight Nexus is a Windows companion that brings flight utilities, voice commands,
camera head tracking and cargo planning into one focused workspace. Pair Flight
Deck on your Android phone or tablet for an intuitive second-screen MFD, or use
the included desktop tools independently.

> Fly your way. Organize your cargo. Keep the cockpit focused.

![Flight Nexus banner](docs/images/flight-nexus-banner.svg)

## Download Flight Nexus

**[Download Windows Setup v0.28.2](https://github.com/ChrisBearded/Flight-Nexus/releases/download/v0.28.2/Flight-Nexus-Setup-v0.28.2.exe)** · 515 MB  
**[Download Flight Deck for Android v1.1.48](https://github.com/ChrisBearded/Flight-Nexus/releases/download/v0.28.2/Flight-Deck-v167-93678e42816a7cd2c91d0f96fba4afd0.apk)** · 6.39 MB

[Release notes, update packages, checksums and notices](https://github.com/ChrisBearded/Flight-Nexus/releases/tag/v0.28.2)

### First-time setup

1. On Windows 11/10 x64, download the Setup executable above and run it. Follow the first-run prompts; pinned prerequisites may require internet and administrator consent. The installer is not Authenticode-signed, so Windows may report an unknown publisher; download only from this repository and verify the listed SHA-256 if needed.
2. Open Flight Nexus from its Start menu shortcut. Choose the modules you want to use. The app has its own local public-release profile.
3. For Flight Deck, install the signed Android APK on your phone or tablet. Connect both devices to your trusted home network.
4. In Flight Nexus choose **Flight Deck MFD**, enable the secure connection, and approve the scoped Windows firewall permission if needed. A secure pairing QR appears for an unpaired device. Open **Pair** on Flight Deck and scan the QR. Keep firewall protection enabled.
5. Cargo planning works independently, including away from the PC. Live controls use your paired PC and game controls/telemetry as configured.

For future releases, the Windows sidebar notifies you when an authenticated update is available. Prepare it when convenient and confirm installation on normal reopen. On Android, use **Settings → Check for Updates** and follow the download and Android installer prompts.

## See it in action

![Flight Nexus 0.28.0 desktop Overview](docs/images/flight-nexus-desktop.png)

*Flight Nexus desktop workspace - actual stable Overview from isolated startup verification.*

![Flight Deck shared cockpit, shown offline in an isolated UI preview](docs/images/flight-deck-cockpit.png)

*Flight Deck — shared cockpit layout, with the Manifest crate icon beside Views.*

![Nexus Cargo Organizer, mixed-resource 3D view with synthetic demo contract](docs/images/cargo-organizer-3d.png)

*Nexus Cargo Organizer — actual shared interface with a synthetic two-resource contract auto-organized on the Ironclad grid.*

## What's inside

| Module | What it does |
| --- | --- |
| Epic Arrival | Custom quantum-travel audio, timing and arrival effects. |
| Head Tracker | Webcam-based head tracking, calibration, response curves and recentering. |
| Voice Command | Local voice command recognition and configurable game controls. |
| Flight Assistant | Search and route to supported destinations using the game navigation interface. |
| Flight Deck MFD | Phone and tablet cockpit controls, supported telemetry, camera views, AFK reminder and cargo manifest. |
| Nexus Cargo Organizer | Ship-specific cargo grids, 2D/3D planning, capacity guides, combined divided-grid views, color-coded resources and independent delivery contracts, with per-contract auto-organize. Available in desktop Tools and Flight Deck. |
| Nexus Hangar | External ship loadout and 3D ship viewer. |
| Nexus Beacon | External mission and blueprint reward search across Stanton, Pyro and Nyx. |

Cargo planning works without pairing to a PC. Live cockpit controls require
the paired companion. Grid fit is not a guarantee that a crate clears physical
ship doors, ramps or aisles. The local AFK estimate is a reminder, not a reading
of the game's internal disconnect timer.

## Tools

- [Nexus Hangar](https://nexus-hangar.fabledhaven2048.chatgpt.site/) — ship views and loadouts; [public UI patch](apps/nexus-hangar/README.md).
- [Nexus Beacon](https://nexus-beacon.fabledhaven2048.chatgpt.site/) — missions and blueprint rewards; [first-party source](apps/nexus-beacon/README.md).
- Nexus Cargo Organizer — bundled desktop tool and Flight Deck Manifest.

## Updates and support


Stable releases are available on this project's Releases page. Update notifications
are optional: install when you're ready, or continue your current flight and update later.
Include the application version, affected module, and reproduction steps when
reporting a problem. Never attach pairing credentials, voice recordings, or logs
containing private information.

## Credits and licensing

Flight Nexus is an independent fan utility, not affiliated with or endorsed by
Cloud Imperium Games or Roberts Space Industries. Star Citizen names and marks
belong to their respective owners. Third-party code, models, fonts, art and data
retain their own licenses; notices and attributions accompany each release. See [credits and sources](THIRD_PARTY_ATTRIBUTIONS.md) and the release's third-party notice archive.
