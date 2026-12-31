# Nexus Hangar: public UI update

[Open Nexus Hangar](https://nexus-hangar.fabledhaven2048.chatgpt.site/). The public standalone app does not require sign-in. The legacy Guest Hangar has a separate invite system.

This folder records the public presentation and offline-install UI change. It is a code-only patch, not a rebuild of the app. It excludes game data, third-party media, translations and model packs, deployment credentials, and Owner-only code or configuration.

- Public Sites baseline v3: `74bfaf95d96adf63951988b9adeb1b8b75a4e4dc`
- Public UI release source v4: `eb353edd7e1ebd0cb6925bf92a8609816b11438d`
- Public shell and service-worker build: `2026123106350001`

## Apply and verify

Use a clean authorized checkout of the **public Sites baseline** above. The two target files are `dist/client/index.html` and `dist/client/sw.js`. From that checkout:

```sh
git apply --check --unidiff-zero /path/to/public-hangar-v4-ui.patch
git apply --unidiff-zero /path/to/public-hangar-v4-ui.patch
git diff --check
node --check dist/client/sw.js
```

The patch does not include the project-branded `dist/client/startup-hangar.webp`. Use the authorized art from the public v4 source if reproducing its splash, or remove the splash markup/CSS and its optional SW entry when using a checkout without that image. Retain the public host's existing mode and its assets/Worker wiring. Check the root, SW, manifest, image and representative existing model routes anonymously before changing links or marking a deployment complete.

## Sources and credits

- [SC Unpacked version-pinned ship and part data](https://github.com/StarCitizenWiki/scunpacked-data/tree/997c6a2e221c432ab8dfd43cbbca640b4e2e8494)
- [UEX community prices](https://uexcorp.space/api/documentation/id/get_items_prices_all/) and [shop locations](https://uexcorp.space/api/documentation/id/get_terminals/)
- [Roberts Space Industries artwork](https://robertsspaceindustries.com/en/comm-link/transmission/21127-Drake-Ironclad), [FleetYards models and renders](https://fleetyards.net/), and Flight Deck overhead studies. Original per-ship credits remain on the hosted app.
- The hosted viewer preserves its separately supplied Model Viewer and Draco license notices.

Nexus Hangar is an independent, unofficial Star Citizen fan tool. Star Citizen and Roberts Space Industries are trademarks of Cloud Imperium Rights LLC. Third-party content retains its respective ownership and terms; this patch makes no claim to relicense or redistribute that content.
