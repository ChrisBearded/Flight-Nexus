# Flight Deck Android public source (v166 / 1.1.47)

This source corresponds to the exact common-tag unsigned APK, SHA-256
`38420a96ac0241b02181a367eb4247fbf831bb9085f9076561a987b11ae6fc45`.
Package: `com.flightnexus.flightdeck`; Android 26+; target SDK 35.
Only one stable GitHub release tag (such as `v0.28.1`) serves both platforms;
Android versionCode 166 is independent and monotonic.

## Build and verify

1. On Windows install Android SDK platform 35, Build Tools 36.0.0, OpenJDK
   25.0.4+16339643-b508.27, and Python 3.14. The build lock verifies exact
   executable and dependency SHA-256 hashes, rather than just versions.
2. Obtain ZXing Java core 3.5.3 from Maven Central
   (`https://repo.maven.apache.org/maven2/com/google/zxing/core/3.5.3/core-3.5.3.jar`)
   and save it to `third-party/core-3.5.3.jar`. Its hash is in build-lock.json.
   The complete matching LICENSE and NOTICE are supplied.
3. Acquire the stock click directly from its original permitted source,
   RescopicSound, UI Click - Menu - Modern Interface - Select Small 01
   (https://pixabay.com/sound-effects/film-special-effects-ui-click-menu-modern-interface-select-small-01-230473/).
   Use is subject to the Pixabay Content License. Do not redistribute the raw
   stock effect separately. Save the exact approved input as
   `src/assets/nexus_user_click.mp3`. The exact alarm audio must also be
   acquired from an authorized original source and placed at
   `src/assets/alarm_loop.ogg`; no exact raw redistribution grant is established
   here. Both hashes and lengths are in asset-and-source-manifest.json.
   A different asset cannot produce the same reference hash.
4. Run:
   `python build.py --sdk C:/path/to/sdk --jdk C:/path/to/jdk --output out/Flight-Deck-v166-unsigned.apk`
   The recipe produces a deterministic unsigned, aligned APK. It refuses
   overwrite and mismatched inputs. Official signing uses an existing
   maintainer-controlled app signing key and is not part of the public source
   or needed for an unsigned audit build.
5. JVM checks (PowerShell, with JDK bin on PATH):
   `New-Item -ItemType Directory -Force .build | Out-Null`
   `javac -encoding UTF-8 -source 8 -target 8 -d .build src/GithubPublicSource.java src/PublicStableVerifier.java tests/GithubPublicSourceTest.java tests/PublicStableVerifierTest.java`
   `java -cp .build com.flightnexus.flightdeck.GithubPublicSourceTest`
   `java -cp .build com.flightnexus.flightdeck.PublicStableVerifierTest`

Source and UI are byte-preserved from the exact unsigned build. The manifest
records each source/asset hash, byte length and (for assets) exact APK member.
The two audio inputs and downloaded ZXing binary are intentionally excluded;
byte-identical local rebuild requires acquiring them separately. The shipped
app is not changed. No compiled APKs/classes, private keys/test certificates,
owner setup or private updater are included. Test RSA pairs are freshly
generated in-memory. Local cockpit pairing still uses user-provided tokens;
no credentials are packaged. Appearance scripts retain historical filenames
but contain generic shared UI only.

## Shared visuals and credits

Independent noncommercial Star Citizen fan companion; not affiliated with or
endorsed by Cloud Imperium Games or Roberts Space Industries. Star Citizen,
ship names, designs, game data and artwork belong to their respective rights
holders. Fandom guidance:
https://support.robertsspaceindustries.com/hc/en-us/articles/360006895793-Star-Citizen-Fankit-and-Fandom-FAQ

Cargo data: SCUnpacked/Star Citizen Wiki
(https://github.com/StarCitizenWiki/scunpacked-data; https://api.star-citizen.wiki/),
pinned 5.0.0-LIVE.13486822. UEX Corp community data (https://uexcorp.space/).
Shared cockpit visuals, launcher branding, Emma and Onyx retained from
Flight Nexus project assets; source/asset manifest provides exact provenance
and hashes. Third-party visual/data rights are not relicensed by any original
code license. Original project permission to use shared assets is distinct
from permission to separately redistribute sources of third-party stock.
No ship model archives are present in this Android source tree.

## Public update boundaries

Public repository identity and public verification keys are pinned in the
source. Check for Updates is user-initiated, GET-only and fail-closed if the
repo is inaccessible or private. New APK downloads need consent, exact signed
manifest/asset validation and system installer consent; bundled interface only.
No private channel fallback, automatic UI cache activation, forced restart or
app-managed downgrade. Mock transport and JVM verifier checks do not substitute
for real signed Android device installation or live GitHub TLS testing.

The three unreferenced visual QA HTML pages remain excluded. Compared with clean public v164, only Android manifest, bundled cargo HTML and compiled native code (bundled UI version) differ. The collapsible crate capacity guide uses actual feasible empty-grid counts for all seven sizes; contracts and placed cargo are unaffected. Counts are estimates, not global packing maxima.
