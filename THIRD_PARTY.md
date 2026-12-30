# Third-party parts and what you may share

Checked on 2026-12-29. This is a practical summary, not legal advice. "Read" says what the statement is based on.

## In short
- **Your own recordings, takes, BVH and CSV files are yours.** The tools below put no claim on them.
- **This repository holds no Unreal assets.** Do not add yours: `MocapStudio\Content` is ignored by git, because it usually holds
  Epic's characters and MetaHumans.
- **Share the plugin, not the installed tracker folder.** Setup makes everybody download the rest from the source. The
  installed folder contains GPL files, and NVIDIA files with the GPU option, which come with conditions when you pass them on.
- **RTMW3D (the optional GPU model): check first before commercial work.** See below.

## Epic Games
Unreal Engine, MetaHuman and the characters that come with them fall under Epic's own licences:
https://www.unrealengine.com/eula/unreal and https://www.metahuman.com/license.

One file here was made from Epic's assets: `Plugins\MangoMotion\Resources\arkit_to_ctrl.json`. It is a table of numbers that says which
MetaHuman face controls belong to each ARKit face value, and the MIT licence does not cover it. **Not verified:** Epic's site refuses
automated readers, so its current text was not read for this summary.

A compiled plugin links to Unreal Engine and falls under Epic's terms as well.

## Models (downloaded by setup)
| file | licence | read |
|---|---|---|
| `pose_landmarker_*.task`, `hand_landmarker.task`, `face_landmarker.task` (Google MediaPipe) | Apache-2.0 | the model cards of BlazePose GHUM 3D, Hand Tracking, Face Mesh V2 and Blendshape V2 all say Apache-2.0; a MediaPipe maintainer says the same of source and models in GitHub issue 6355 |
| `rtmw3d-x.onnx` (OpenMMLab RTMW3D, ONNX file by Soykaf on Hugging Face), optional | Apache-2.0 according to the model page | see the warning |

**RTMW3D warning.** The licence of the file is Apache-2.0, but according to its paper (arXiv 2407.08634) it was trained on
a mix of public datasets, among them H3WB, UBody, DNA-Rendering, AIC and Human-Art. Each has its own terms, and research
datasets often exclude commercial use. Whether that reaches the trained model is legally unsettled. The default MediaPipe
tracker does not use this model, so commercial teams can simply not install the GPU extras.

## Python packages (downloaded by setup, exact versions in `Plugins\MangoMotion\Content\Python\Tracker\requirements.lock`)
| licence | packages |
|---|---|
| Apache-2.0 | mediapipe, opencv-contrib-python, absl-py, flatbuffers, aiohttp (also MIT), aiosignal, frozenlist, multidict, propcache, yarl, tzdata, cryptography (or BSD), packaging (or BSD) |
| BSD | numpy, scipy, av, segno, imageio-ffmpeg, contourpy, cycler, kiwisolver, colorama, idna, protobuf, pycparser, pygments, python-dateutil |
| MIT and similar | onnxruntime-gpu, attrs, cffi (MIT-0), fonttools, iniconfig, pillow (MIT-CMU), pluggy, pyparsing, pytest, sounddevice |
| PSF | Python 3.12, matplotlib, aiohappyeyeballs, typing-extensions |
| MPL-2.0 | certifi |
| **NVIDIA proprietary**, only with the GPU option | nvidia-cublas, cufft, curand, cudnn, cuda-runtime, cuda-nvrtc, nvjitlink |

Bundled inside those packages:
- `av` contains FFmpeg libraries together with **x264 and x265, which are GPL**.
- `imageio-ffmpeg` contains an FFmpeg program built as **GPL version 3**.
- `opencv-contrib-python` contains an FFmpeg library (LGPL).

Using them is free for everybody, also commercially. The conditions start when you hand the files to others. H.264 and H.265 are also covered by patents in some countries.

## Tools that setup can download
| tool | licence |
|---|---|
| uv (Astral), python-build-standalone | MIT or Apache-2.0; MPL-2.0 for the build scripts, PSF for Python |
| Microsoft C++ compiler and Windows SDK, only for building from source with `setup.bat build` | Microsoft Visual Studio licence. **Do not pass `toolchain\` on.** Read the terms: organisations above Microsoft's size limits need a paid Visual Studio licence |

## Pictures and video in `docs\`
The performer is a digital character. The face in the tutorial and in `panel-face.png` is from "Lightning Safety for the Deaf and Hard of
Hearing Community", US National Weather Service, public domain. The voice was made with Kokoro text to speech. The mango logo was drawn
for this project.

## Mango Motion itself
MIT, see `LICENSE`. The model files, packages and tools above keep their own licences.
