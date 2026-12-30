# Getting Mango Motion on Fab

Fab is Epic's store. It replaced the Unreal Marketplace. This is the checklist for the owner of this project, checked on 30 December 2026.
**(U)** = not verified at the original source. Nothing here is legal or tax advice.

## In short
- It can be done, and a free listing is allowed. Two things stand in the way: the plugin must work on **Unreal 5.9**, and Epic must accept
  that it **downloads Python and starts it**.
- Do the steps in this order. Ask the question in step 1 first, because the answer may change the plugin.

## Ready in this version
- Python files only below `Content/Python`, no hyphens in file names, a copyright line in each source file.
- Nothing is downloaded or started before the user clicks. Downloads are checked with SHA-256.
- Nothing is written into the plugin folder. On Fab it is installed inside the engine folder [1].
- The guide is in English and free, which Epic requires [1].

Check these again on the final package in step 4.

## To do, in order

**1. Ask Fab Support about the download.** This is the biggest risk. We found no written rule against it, but a developer of another plugin quotes a
Fab review: "the plugin must not download or launch executables on its own" [2]. That plugin did so without a click; ours waits for a click. We
found no plugin on Fab that installs Python and its packages by itself. Another plugin does download about 9 GB of models after a click [3]. Text to send:

> Hello, I am preparing a free code plugin for Unreal Engine, Windows only. It tracks people in video with Python, in a separate process on the
> user's own PC. The submitted zip contains no executables. After the user clicks "Set up", chooses a folder and sees the size, the plugin downloads
> Python 3.12, open-source Python packages (some contain native DLL files) and model files from GitHub, PyPI and Google, about 1 GB. All
> downloads are checked with SHA-256 and go to the chosen folder, not to the engine or the project. Nothing is downloaded or started without a click.
> 1. Is this allowed? 2. If not, is it allowed when the user installs Python themselves, points the plugin to it, and the plugin only downloads packages and models after a
> click? 3. What must I declare in the listing and in the third-party software form? Thank you.

If the answer to 1 is no and to 2 is yes: the plugin can do that already, see *Use my own Python 3.12* under *Advanced* in the setup. For the store version, make that the
only way. The easy version stays on GitHub.

**2. Make it work on Unreal 5.9.** The first submission must support the newest version [1], and 5.9 came out on 10 December 2026 [4]. Install 5.9,
build, run all tests and look at the animation. This version was made for 5.8 only. Each engine version needs its own zip.

**3. Make the publisher account** on [fab.com](https://www.fab.com) > *Publish* > *Get Started* [5].
- Accept the agreement. Read it yourself, above all what it says about also offering the plugin elsewhere **(U)**.
- Choose a publisher name without "Epic" or "Unreal" [1].
- *Trader check:* EU law asks whether you sell as a business. A trader shows ID and has some details published; a private street address and phone number can
  be hidden. A non-trader's details stay private, but buyers see a notice [6].
- **The contact email is public in both cases [6].** Make a separate address for it.
- Fill in tax and payout details with Epic's payment partner. Ask an accountant about income tax and VAT before you ask money for it **(U)**.

**4. Make the store package.** `tools\package_plugin.bat` makes a `-Source.zip` for this and checks most rules. Do not send the normal zip from GitHub: no `Binaries`, `Intermediate`,
`.exe` or `LICENSE` file may be in it [1][7]. Another developer says that test code is refused too [2], so the script leaves `MangoMotionTests.cpp` out.
- `package_plugin.ps1` and `check_package.ps1` now write and expect `5.8.0`; change that for 5.9. In the `.uplugin`: `EngineVersion` `5.9.0`, `PlatformAllowList` `Win64` on each module, later `FabURL` [1].
- Test it with `RunUAT.bat BuildPlugin -Plugin=... -Package=... -Rocket`. It must give no errors or serious warnings [1].
- Paths of at most 170 characters. Extra folders need `Config/FilterPlugin.ini` [1].
- Install the result in an empty project on a second PC, and follow the guide word for word.

**5. Make the listing** with the text below. Declare all third-party software, see [THIRD_PARTY.md](../THIRD_PARTY.md) [1].

**6. Send it in.** Epic builds it, then people review it. *Changes needed* can be repaired; *Declined* means a new listing [8]. One publisher waited 27 days
in December 2026 [9]. Choose manual publishing, so that you can check the page first.

**7. After approval:** put the `FabURL` in the plugin, link the page in the README, and answer questions. A support channel that you really read is required [1].
The GitHub issues page may do **(U)**.

## Listing text (draft)

**Title:** Mango Motion: Video Mocap (25 characters; 30 or less is advised [8]). Keep "Unreal" and "MetaHuman" out of title, logo and thumbnail.

**Short description:** Turn video from phones, webcams or files into body, hand and face animation. Runs on your own PC.

**Long description:**

> Put two to four cameras around one performer, record, and get one body animation. Phones join by QR code in the browser, without an app. The cameras find
> their positions while the performer walks around, so you need no printed board. Add the face at the same time or later. Build a cutscene with one click, or export FBX
> and BVH.
>
> **Before you buy or download:** Windows 64-bit only. After you click Set up, the plugin downloads Python, open-source packages and tracking models (about
> 1 GB) from GitHub, PyPI and Google to a folder you choose, and runs them as a separate process. Video is processed on your PC. One performer at a time; cameras must stand still. One
> camera works, but depth is then a guess. Made for MetaHuman bodies and faces. Uses engine plugins that Epic marks as beta: [list them for 5.9].
> Free guide and source code: github.com/LeonBoussen/MangoMotion

Add what is tested by then. Real phones, iPhones and USB cameras are **not tested yet**. Test them before you publish, or say so in the listing.

**Tags:** mocap, motion capture, markerless, animation, video, face capture, body tracking, hand tracking, cutscene, phone, webcam, BVH, FBX (at most 25 **(U)**).

**Media:** one thumbnail (size **(U)**) and at least one image or video [5]. Images: 1920 x 1080 or larger, under 3 MB each, 25 MB together. Video: 1920 x 1080, MP4, at most
300 MB [10]. Our present pictures are smaller and the tutorial shows the old name, so make new ones.

**"Made with generative AI?" Answer: yes.** A large part of the code and texts was made with AI help. The form asks for it [1], and a wrong answer can lead
to removal [11].

## Price and licence

| Option | Licence on Fab | Good to know |
|---|---|---|
| **Free** (advised to start) | CC BY or Standard | Brings testers, and expectations stay fair while real phones are untested |
| Paid, from $0.99 | Standard, per seat | You keep 88 %, paid out from $100 [5]. Buyers expect support, and the same code is free on GitHub |

MIT is not a choice on Fab [12]. As owner of the code you can offer it there under the Standard licence and keep MIT on GitHub. Is code from other contributors in it? Then keep their
MIT notice. The packages that setup downloads keep their own licences, and some contain GPL parts. The Standard licence limits combining with GPL material, so ask about
this in step 1 too if you choose that licence.

**The name:** we found no other product called Mango Motion, but a company called Mango Animate sells animation software. Trademark registers were not searched **(U)**. Search EUIPO and USPTO
before you spend money on the name.

## Sources
1. [Fab technical requirements](https://www.fab.com/technical-requirements)
2. [Unreal-MCP: architecture notes](https://github.com/IvanMurzak/Unreal-MCP/blob/main/docs/ARCHITECTURE.md), second-hand; Epic's own message was not seen **(U)**
3. [Text To Anim](https://www.fab.com/listings/a752158e-6e40-4221-8600-8ce4683e65a0)
4. [Unreal Engine 5.9 released](https://forums.unrealengine.com/t/unreal-engine-5-9-released/2880274)
5. [Get started as a publisher](https://dev.epicgames.com/documentation/fab/publisher-get-started-in-fab)
6. [Trader information](https://legal.epicgames.com/epicgames/marketplace-disclosure-requirements)
7. [Forum: rejected for Binaries and licence file](https://forums.unrealengine.com/t/2693747)
8. [Publishing on Fab](https://dev.epicgames.com/documentation/fab/publishing-assets-for-sale-or-free-download-in-fab)
9. [Forum: waiting time](https://forums.unrealengine.com/t/2883126)
10. [File and media requirements](https://dev.epicgames.com/documentation/fab/asset-file-format-and-structure-requirements-in-fab)
11. [Forum: AI label](https://forums.unrealengine.com/t/update-on-products-generated-with-ai/2523501)
12. [Licences and prices](https://dev.epicgames.com/documentation/fab/licenses-and-pricing-in-fab)
