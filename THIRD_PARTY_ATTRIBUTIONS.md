# Credits and sources

Flight Nexus is an independent noncommercial fan companion for Star Citizen. It is not affiliated with or endorsed by Cloud Imperium Games or Roberts Space Industries. Star Citizen, Roberts Space Industries, ship names, designs, artwork, and game content belong to their respective rights holders.

## Ecosystem data and artwork

- **Cloud Imperium Games / Roberts Space Industries** — Star Citizen universe, ship designs and official artwork. [RSI Fankit and fandom guidance](https://support.robertsspaceindustries.com/hc/en-us/articles/360006895793-Star-Citizen-Fankit-and-Fandom-FAQ).
- **Star Citizen Wiki / SCUnpacked maintainers** — [SCUnpacked](https://github.com/StarCitizenWiki/scunpacked-data) game data and [Star Citizen Wiki API](https://api.star-citizen.wiki/). Cargo and Beacon are pinned to 5.0.0-LIVE.13486822; Hangar currently uses the earlier pinned 4.10.3 loadout catalog with 5.0 purchase data. Game data may differ after a patch.
- **UEX Corp and its community contributors** — [UEX API](https://uexcorp.space/api/documentation/), commodity and shop reports.
- **FleetYards** — [FleetYards](https://fleetyards.net/), model sources/renders shown in Nexus Hangar. Ship models copyright Cloud Imperium Games. Creator/source attributions and model copyright notices are retained. Do not offer raw model source archives as a separate downloadable asset unless the applicable rights grant covers it.
- **EverArk** — [contract reward reference](https://everark-sc.com/en/missions?reward=bp).
- **CCU Ladder** — [blueprint reference](https://cculadder.com/blueprints/).
- **Google model-viewer and Draco** — renderer and compression libraries, their separate license notices accompany the Hangar viewer.
- **Nexus Hangar** and **Nexus Beacon** remain external hosted tools linked from Flight Nexus. Their own current source credits and data limitations also apply.

## Sound and shared visuals

- RescopicSound — *UI Click - Menu - Modern Interface - Select Small 01*, [Pixabay source](https://pixabay.com/sound-effects/film-special-effects-ui-click-menu-modern-interface-select-small-01-230473/), used only as an integrated UI effect under the [Pixabay Content License](https://pixabay.com/service/license-summary/). Not separately offered as stock audio.
- Original generated interface effects and original abstract banner designs — Flight Nexus project; retain provenance and hashes from the input manifest.
- Emma and Onyx — shared generic Flight Nexus holographic audiovisual assets. Personal Serenity is owner-only and not part of the shared source or package.
- User's own quantum soundtrack and personal sound libraries are not included; Epic Arrival can use locally configured audio.

## Code and dependency notices

The original source license and each third-party component's own license remain distinct. Include the complete matching notices with the final release, not only this credit summary. Verified dependency sources include:
- CPython and its bundled libraries; [Python license](https://docs.python.org/3/license.html).
- ZXing QR core 3.5.3 — [Apache-2.0 upstream](https://github.com/zxing/zxing).
- ONNX Runtime — [MIT upstream](https://github.com/microsoft/onnxruntime), actual package LICENSE and ThirdPartyNotices included.
- Whisper.cpp v1.8.3 and matching quantized Whisper models — [MIT upstream](https://github.com/ggml-org/whisper.cpp/blob/v1.8.3/LICENSE), [model source](https://huggingface.co/ggerganov/whisper.cpp).
- Sherpa-ONNX / streaming Zipformer and English keyword-spotter — [model source](https://huggingface.co/csukuangfj/sherpa-onnx-streaming-zipformer-en-2023-06-26) Apache-2.0 and [KWS licensing confirmation](https://github.com/k2-fsa/sherpa-onnx/issues/3802).
- RapidOCR/PaddleOCR models — [Apache-2.0 model notice](https://github.com/RapidAI/RapidOCR/blob/main/python/MODEL_LICENSES.md), separately verify dictionaries and fonts.
- Vosk, FlatBuffers, pygame-ce, OpenCV, NumPy, Shapely, Tesseract and other providers — see actual release-specific pinned provider manifest and included upstream notices.

The release includes the matching third-party notice archive and corresponding source materials. Raw stock audio, runtime binaries and separately licensed asset inputs are not included as standalone source-repository downloads. The relevant rights holders' terms and exact source/build manifests apply.
