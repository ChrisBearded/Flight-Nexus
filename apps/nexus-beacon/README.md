# Nexus Beacon

First-party static web app source from Nexus Beacon v5. Production: https://nexus-beacon.fabledhaven2048.chatgpt.site/

Search Star Citizen contracts across Stanton, Pyro and Nyx and inspect possible blueprint rewards. This snapshot excludes the third-party data catalog and hosting credentials.

## Local build

Supply an independently obtained, authorized and normalized JSON array, e.g. this purely synthetic schema example:

```json
[{"id":"demo","name":"Example delivery","meta":"Example · Delivery · Stanton","rank":"Example","groups":[{"rule":"Possible blueprint reward","rewards":[{"id":"example","name":"Example blueprint"}]}],"source":"https://example.com/","version":"EXAMPLE","payoutKind":"calculated","sourceSystems":["Stanton"]}]
```

Optional verified payout, route and coverageSystems fields may also be supplied. With Python 3.10+:

    python build.py --catalog /path/to/authorized-normalized-catalog.json
    python -m http.server 8000 --directory dist

Open http://localhost:8000. Root hosting is required by the current manifest and service worker. The build helper does not fetch or scrape data; conversion of authorized upstream data to this schema remains an external prerequisite. Production data is pinned to Star Citizen 5.0 LIVE.13486822.

## Credits

- Star Citizen Wiki mission API: https://api.star-citizen.wiki/missions?version=5.0.0-LIVE.13486822
- EverArk contracts: https://everark-sc.com/en/missions?reward=bp
- CCU Ladder blueprints: https://cculadder.com/blueprints/
- Pinned SCUnpacked data export: https://github.com/StarCitizenWiki/scunpacked-data/tree/95b25badeda29bf307bf35efc8fc0f2e2083e41c

The in-app source credits are preserved. Nexus Beacon is an unofficial fan companion, not affiliated with or endorsed by CIG/RSI. Star Citizen names, game data, and third-party content remain subject to their respective rights holders. The first-party project license does not grant redistribution rights to upstream game data or third-party content. No private configuration or user records are included.
