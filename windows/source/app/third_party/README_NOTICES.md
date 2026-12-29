# Third-party notices — Flight Nexus self-contained QA

This document accompanies a **local QA-only** package. It does **not**
declare the installer approved for public or private redistribution.
A component's project-level license is not always sufficient evidence for
every model weight, native dependency, font, recording, or other artifact.

- **Python 3.14:** runtime/LICENSE.txt (CPython PSF and referenced notices).
- **MediaPipe 1.2.3:** runtime/Lib/site-packages/mediapipe-1.2.3.dist-info/licenses/LICENSE and NOTICE, Apache 2.0. The Face Landmarker .task file is served by Google and its individual BlazeFace, FaceMesh and Blendshape model cards identify Apache-2.0; independent rights confirmation for the complete combined .task artifact remains pending.
- **RapidOCR:** Apache-2.0, see licenses/RapidOCR-Apache-2.0.txt and licenses/RapidOCR-MODEL_LICENSES.md; default PP-OCRv6 ONNX and legacy classifier weights require exact source/notice review.
- **Vosk API:** Apache-2.0, see licenses/vosk-api-Apache-2.0.txt; English model vosk-model-small-en-us-0.15 listed Apache-2.0 at https://alphacephei.com/vosk/models .
- **Tesseract OCR:** included vendor doc/LICENSE and bundled native/traineddata files under app/epic_module/src/Tesseract-OCR; exact native library and traineddata notice review outstanding.
- **pygame-ce 2.5.8:** LGPL-2.1-or-later, see licenses/pygame-ce-LGPL-2.1.txt. Source: https://github.com/pygame-community/pygame-ce/tree/v2.5.8 . The Python package and native libraries are distributed as loose files in runtime/Lib/site-packages so users can substitute compatible library files; full LGPL source/relinkability/third-party SDL notice compliance remains to be independently reviewed.
- **flatbuffers:** Apache-2.0, licenses/flatbuffers-Apache-2.0.txt.
- **tqdm:** MPL-2.0 AND MIT, licenses/tqdm-LICENCE.txt and the full MPL text licenses/Mozilla-MPL-2.0.txt.
- **Other Python wheels:** see third_party_packages_qa.json for 50 recorded package names, versions, license declarations and paths to their existing original LICENSE/NOTICE files embedded in the runtime and voice_deps directories. Use that manifest to perform final third-party obligations checks; it is not a compliance certificate.

Interface click/start/stop/confirmation WAVs are original waveforms generated
programmatically for the QA build. The owner's private soundtrack, Mixkit
confirmation sample, warhorn recordings, credentials and hardware IDs are
excluded. The old OpenTrack program and its neural ONNX face models are
also excluded.

**No redistribution clearance is granted by this file.** Check the release
review gate and the final artifact before uploading or issuing invitations.
