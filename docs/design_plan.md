# Design plan

Where markerless motion capture stands in December 2026, what other projects do well and badly, and what Mango Motion should build next.

**How sure is this?** Based on web research on 29 December 2026: papers, repositories, licence files, vendor pages, forums and issue
trackers. Numbers come from the linked source, not from our own tests, and numbers from different papers cannot be compared with each
other or with ours. *Preprint* means nobody else has confirmed it yet. *Not verified* means we could not read the original. Licence notes
are a reading by non-lawyers.

- [In short](#in-short) · [The cutting edge](#the-cutting-edge) · [Other projects](#other-projects) · [Lessons](#lessons)
- [Design principles](#design-principles) · [Roadmap](#roadmap) · [Licence traps](#licence-traps) · [Not doing](#not-doing) · [Open questions](#open-questions) · [Sources](#sources)

## In short

1. **One camera is no longer our game.** Epic offers a free plugin that turns one video into body, hands and face inside Unreal [1][2]. One
   camera also cannot see depth: on a static camera the best published methods are still about 8 to 14 cm off in world space [3].
2. **Several cheap cameras are.** Between one phone and a studio with six fixed cameras there is almost nothing. Epic's users ask for it
   [1][4]. Rokoko is ending its dual-camera mode because setup was "still quite cumbersome" and one camera gave better data [5]. So ours must be
   **easy and visibly better**.
3. **Adding a face later is badly served everywhere.** Forum threads from 2021 to 2026 describe heads that come off and lost head rotation
   [6][7]. We found no product with a guided way to do it. Mango Motion now has one.
4. **The biggest risk is that we measured only digital performers.** A test on real footage comes before any new model.

## The cutting edge

| Topic | State of the art | What it means for us |
|---|---|---|
| **One camera** | [SAM 3D Body](https://github.com/facebookresearch/sam-3d-body) (Meta) is the best open image model whose licence allows commercial use, with conditions. [GEM-X](https://github.com/NVlabs/GEM-X) (NVIDIA) is an open, commercially usable full pipeline. FAB (preprint) reports the lowest error and 39 frames per second, but no code was found [3] | Use one camera for preview and quick work. Do not try to win here |
| **Several cameras** | "Trust the Ray" (preprint) runs SAM 3D Body per camera and trusts each view *across* its line of sight but not *along* it. With two calibrated cameras the median error fell from 37.8 to 29.4 mm, and the worst case from 1214 to 56 mm [8] | The most promising step. It mostly rescues bad camera positions, which is what beginners have |
| **No calibration** | Networks such as [VGGT](https://github.com/facebookresearch/vggt), [MapAnything](https://github.com/facebookresearch/map-anything) and [Depth Anything 3](https://github.com/ByteDance-Seed/Depth-Anything-3) guess camera angles within a few degrees. World positions are still decimetres off or worse [9]. [Caliscope](https://github.com/mprib/caliscope) calibrates from one walking video and publishes its accuracy | Our approach, measuring from the performer's movement, is sound. Use networks only as a starting guess, and Caliscope as the yardstick |
| **Hands** | The strongest known models need MANO, so no commercial use. EgoHand (NVIDIA) and the hands of SAM 3D Body are usable [10] | First SAM 3D Body, then EgoHand on close crops |
| **Face** | No open, commercially usable model was found that is shown to beat MediaPipe. [Audio2Face-3D](https://github.com/NVIDIA/Audio2Face-3D-SDK) makes lips from sound | Keep MediaPipe; sound as a fallback for lips |
| **Contact and physics** | Simple height and speed rules find foot contact with an F1 score of 0.46 to 0.62, learned ones 0.7 to 0.9 [3]. Physics makes motion believable, not more accurate | Contact as a soft hint in the solver, and more than feet only |
| **Time** | Consumer phones read a picture line by line in about 15 to 30 ms [11]. A hand at 5 m/s moves up to 10 cm in 20 ms | Our solver ignores this. Modelling it needs no new model and has no licence risk |

## Other projects

| Project | Does well | Does badly |
|---|---|---|
| **Epic MetaHuman Animator + markerless plugin** (free, local) | One video gives body, hands and face. "No cloud, no credits, no hassle" [1] | One performer, one static camera. Users report depth errors, leaning, snaps every 192 frames, vague errors, and a blocked unsigned DLL [1][4] |
| **Move AI** (cloud, from $18 a month) | A walking person can be the calibration. Good advice on clothes and shoes [12] | The multi-camera line now wants Z CAM cameras and Ubuntu. The one-camera app stops at 60 seconds [12] |
| **Rokoko Vision** (cloud) | Small filters named after the fault: knee pop, toe bend, treadmill [5] | Dual camera is ending. Fingers are missing, and the face is a separate product |
| **DeepMotion, QuickMagic, Plask** (cloud) | Foot lock with plain choices; video check before processing; presets per target program | Trying again costs credits, clips are short, credits expire |
| **Autodesk Flow Studio** (cloud) | Publishes its limits with exact numbers | At most 2 minutes and 15 shots per project |
| **Theia3D, Vicon Markerless** (studio) | Report sync and calibration per camera and offer to fix it; track props | Need six or more synchronised cameras and a high budget |
| **FreeMoCap** (AGPL) | Honest accuracy tests; can redo later steps without tracking again | The printed board is where people fail. "Multi Camera Calibration Failure" is one of its most discussed issues [13] |
| **OpenCap** (free cloud for research) | Set up in minutes with two iPhones | No hands or face. Reports of downloads that never finish |
| **Pose2Sim, Caliscope** (BSD) | Clear accuracy targets; calibration from walking | Configuration files; one bad camera can stop everything |
| **XR Animator, SysMocap, VMagicMirror** | Movement on screen within a minute, no setup | One camera, sliding feet, made for avatars and not for takes |

Two cloud services closed this year: Meshcapade, after Epic bought it, and Radical. Files on your own disk do not disappear.

## Lessons

**What works, and we copy**
- A person as calibration, instead of a printed board.
- Files are a normal way in. Rokoko saw over 90 % of users upload separate recordings [5].
- Filters named after the fault people see, not after the mathematics.
- A public list of what the tool cannot do.

**What goes wrong, and we avoid**
1. **Problems show up after the wait.** A user spent three hours to get "a moving head" [1]. Check the video in the first seconds.
2. **Errors name the symptom.** "Frame rate is zero" helps nobody. Say what to do.
3. **One bad camera breaks everything.** Leave it out and say why.
4. **A second attempt costs money or a full run.** Keep the 2D tracking, so another attempt takes seconds.
5. **Face and body are two products**, and joining them is left to the user.
6. **One smoothing slider for everything.** Calm when still, light in fast motion.
7. **Free code around weights that are not free.**

## Design principles

1. **Several cheap cameras, no lab.** From unpacking to the first take in under fifteen minutes, without printing anything.
2. **Show it before the wait.** Every camera gets a green, orange or red check before processing.
3. **Every message says what to do next**, next to the button that was pressed.
4. **Nothing is final.** Face, foot contact or a few seconds can be redone without touching the rest.
5. **Local and open files.** No account, no upload, no expiry date.
6. **Commercial use stays possible by default.** Models with conditions are optional and clearly marked.
7. **No claim without a measurement**, and say what it was measured on.

## Roadmap

### Done
- **A real plugin, easy to install** (0.2.0). Copy one folder into any Unreal 5.8 project, also without C++, and press *Set up*. The tracker is
  installed once per PC and shared by all projects. How it is built: [PLUGIN.md](PLUGIN.md).
- **Guided face layer.** *Add / replace face layer* asks for a phone, webcam, video or existing animation. It shows the picture, plays the
  cutscene while you act, stops at the end, and puts the face in sync by the clocks of both. The body keeps its head movement.

### Next: trust
| # | What | Why | Done when |
|---|---|---|---|
| 1 | **Real test footage**: 3 to 4 real phones, one performer, distances measured with tape, walking, dancing, sitting and floor work | Everything so far is synthetic | The error on real footage is published, whatever it is |
| 2 | **Check before processing**: whole body and feet in view, enough walking, light, frame rate, cameras opposite each other | Lesson 1. Opposite cameras are the worst case in [8] | A bad setup is reported within 10 seconds, before *Process* |
| 3 | **One camera against all cameras**, side by side on your own take | Shows whether the extra phones were worth it | One button, seen from the side |
| 4 | **Take list**: name, number, stars, score, *Retake* with the same calibration | Retakes are normal work | No take is ever overwritten |

### Then: accuracy
| # | What | Expected gain | Effort | Licence risk |
|---|---|---|---|---|
| 5 | **Time per picture line**: estimate readout, offset and clock drift per camera | Up to centimetres on fast hands and feet, nothing on slow scenes | medium | none |
| 6 | **SAM 3D Body as optional "best quality"**, fused by trusting each view across its line of sight | Fewer very bad results with two cameras; better head, hands and back views. About 0.25 s per picture on a laptop GPU, so a minute from four cameras may take half an hour | large | low to medium: users must request the model themselves |
| 7 | **Hands**: the hand output of 6, then EgoHand on close crops | Literature suggests better than our 4 cm; how much is unknown | medium | low |
| 8 | **Contact beyond feet**: heel and toe apart, hands, knees and back on the floor | Sitting and floor work become usable | medium | none to low |
| 9 | **Starting guess for cameras** from VGGT-1B-Commercial, MapAnything-Apache or DA3-Base when movement is not enough | Fewer failed recordings, not a better average | medium | low, if exactly these versions are used |

### Later: comfort
| # | What |
|---|---|
| 10 | **Redo a few seconds** with other settings and a smooth join |
| 11 | **Foot contact on the timeline**, to see and edit: auto, always, never |
| 12 | **Health per camera** after processing: offset in frames, bumped camera, with a button to fix it |
| 13 | **Filters by fault**: knee pop, toe bend, leaning, shaking at rest |
| 14 | **Lips from sound** when the face is turned away |
| 15 | **Two performers**, then one prop with a printed marker |

**Order matters:** 1 comes before 5 to 9, because without real footage we cannot tell whether they help. Items 6, 7 and 9 stay out if they do
not beat the current version on that footage.

## Licence traps

A method is as free as its strictest part: code, trained weights and body model.

- **SMPL, SMPL-X, MANO:** research only without a paid licence. That closes WHAM, TRAM, HaMeR and HSfM for commercial work, although their
  code is MIT. Open alternatives are [MHR](https://github.com/facebookresearch/MHR) and [SOMA](https://github.com/NVlabs/SOMA-X).
- **GVHMR:** its 2026 licence names animation production for entertainment as *not* allowed.
- **One name, two licences:** VGGT, Depth Anything 3, MapAnything and Kimodo each have free and non-commercial versions.
- **Sapiens2:** forbids "biometric processing" and lets Meta audit users.
- **RTMW3D, our own optional GPU model:** the file says Apache-2.0, but part of its training data is research only. That is why it is not
  installed by default. Item 6 could replace it.
- **AGPL:** FreeMoCap. Learn from it, but do not copy its code into this MIT project.

## Not doing

- Competing with Epic on one camera. If a comparison shows theirs is better, the guide will say so.
- A cloud service or accounts.
- Physics training per clip: slow, and it does not make the result more accurate.
- A phone app, unless the browser turns out not to be good enough.

## Open questions

- How good is it with real phones, iPhones, and moving clothes? **Not tested yet.**
- Does Epic's licence for its markerless plugin hold surprises? We read about it in the press and on the forum, not in the licence.
- Do research-only training data restrict the weights made from them? Legally unsettled.
- Prices and terms of commercial tools change. We could not read the current prices of Flow Studio and the studio systems, nor how cloud
  services may use uploaded footage, so this plan makes no claim about that.
- We could not read Reddit or G2, so commercial tools may be judged too mildly here.

## Sources

1. [Epic's markerless plugin, forum thread](https://forums.unrealengine.com/t/epic-games-metahuman-animator-markerless-motion-capture-plugin/2729293)
2. [MetaHuman 5.9 release notes](https://dev.epicgames.com/documentation/metahuman/metahuman-5-9-release-notes-in-unreal-engine)
3. [FAB, preprint, November 2026](https://arxiv.org/abs/2611.25801), which also re-ran other methods (RICH data set, static camera)
4. [Lean at a distance, forum thread](https://forums.unrealengine.com/t/lean-issue-at-distance-when-using-markerless-mocap-plugin/2833015)
5. [Rokoko Vision](https://www.rokoko.com/products/vision) and [its prices](https://rokoko.com/pricing/)
6. [Head comes off the body, forum thread](https://forums.unrealengine.com/t/combining-livelink-recorded-face-animation-and-body-animation-disconnects-head-from-body/596373)
7. [Blending face and body in 5.8, forum thread](https://forums.unrealengine.com/t/blending-animation-in-unreal-5-8-issue/2733427)
8. ["Trust the Ray" (RLA), preprint, November 2026](https://arxiv.org/abs/2611.23513), CMU Panoptic, calibrated and synchronised cameras
9. [HSfM](https://arxiv.org/abs/2412.17806), [HAMSt3R](https://arxiv.org/abs/2508.16433), [AHAP](https://arxiv.org/abs/2602.23951)
10. [EgoHand](https://arxiv.org/abs/2610.30293), [SAM 3D Body](https://arxiv.org/abs/2602.15989)
11. [Rolling shutter pose, June 2026](https://arxiv.org/abs/2606.26863); the 10 cm is our own calculation
12. Move AI: [calibration by a person](https://docs.move.ai/knowledge/genesis-recording-a-human-calibration), [equipment](https://docs.move.ai/knowledge/genesis-equipment-list-requirements), [prices](https://docs.move.ai/knowledge/move-one-pricing)
13. FreeMoCap: [calibration problems](https://docs.freemocap.org/guides/calibration-troubleshooting), [issue 258](https://github.com/freemocap/freemocap/issues/258)

More: [DeepMotion](https://www.deepmotion.com/release-updates) · [QuickMagic](https://www.quickmagic.ai/pricing) · [Plask](https://plask.ai/pricing) ·
[Flow Studio limits](https://help.wonderdynamics.com/working-with-wonder-studio/getting-started/platform-limitations) · [Theia3D](https://docs.theiamarkerless.com/) · [Vicon](https://info.vicon.com/markerless) ·
[OpenCap](https://github.com/opencap-org/opencap-core) · [Pose2Sim](https://github.com/perfanalytics/pose2sim) · [GVHMR licence](https://github.com/zju3dv/GVHMR/blob/main/LICENSE) · [Sapiens2](https://github.com/facebookresearch/sapiens2) ·
[Meshcapade](https://meshcapade.com/) · [Radical](https://www.cgchannel.com/tag/radical/)
