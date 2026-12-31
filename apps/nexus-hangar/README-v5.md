# Nexus Hangar v5 public UI fix

[Open Nexus Hangar](https://nexus-hangar.fabledhaven2048.chatgpt.site/).

The delta is text-only. It restores the existing overhead art for a failed color-art URL, preserves official-reference credits when present, allows the existing alternate overhead if primary art is unavailable, and labels the existing base cargo value explicitly. It introduces no assets or catalog data, changes no model routes, uses no Owner configuration, and does not implement or alter loadout selection logic.

- Public Sites v4 baseline: `eb353edd7e1ebd0cb6925bf92a8609816b11438d`
- Public Sites v5: `83b9ec9779ece490b6bef40d88163cb92fc94385`
- Browser build: `2026123106500001`

Apply in an authorized clean public v4 Sites checkout:

```sh
git apply --check --unidiff-zero /path/to/public-hangar-v5-ui.patch
git apply --unidiff-zero /path/to/public-hangar-v5-ui.patch
git diff --check
node --check dist/client/sw.js
```

Existing credits remain: [SC Unpacked](https://github.com/StarCitizenWiki/scunpacked-data/tree/997c6a2e221c432ab8dfd43cbbca640b4e2e8494), [UEX](https://uexcorp.space/), [Roberts Space Industries](https://robertsspaceindustries.com/), [FleetYards](https://fleetyards.net/) and Flight Deck overhead studies. Existing artwork and model assets and Model Viewer/Draco licenses remain with the hosted app; they are not included or relicensed here. Nexus Hangar is an independent, unofficial Star Citizen fan tool.
