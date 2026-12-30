# Changelog

## 0.2.0 (2026-12-30)

Mango Motion is now a real plugin: copy one folder into any Unreal Engine 5.8 project.

**New**
- The plugin folder `Plugins/MangoMotion` is complete. It works in projects without C++ and does not need this repository.
- **Set up** button in the panel. It installs the tracker (a download of about 1 GB) once per PC, in a folder that you choose. All your projects share it.
- The panel checks what your project needs and offers a **Fix** button where it can. A toolbar button opens it.
- `tools\package_plugin.bat` makes the zip that people install.
- Logo, changelog and guide for contributors.

**Changed**
- New name: the project was called MovVidCap, and the plugin was called VidMocap. In code and folder names it is now `MangoMotion`,
  the Python package is `mangomotion`, and environment variables start with `MANGOMOTION_`.
- The tracker is no longer installed inside the project folder. If you used 0.1.0, see [Coming from 0.1.0](docs/GUIDE.md#coming-from-010).
- The project in `MocapStudio` is now only a test project for developers.

**Still works**
- Takes from 0.1.0 (`.vmtake.json`), and animations and cutscenes that you made with VidMocap.

## 0.1.0 (2026-12-29)

First public version, under the name MovVidCap / VidMocap.

- Body, hands and face from phones, USB cameras, webcams or video files.
- Calibration from walking around, without a printed board.
- Cutscenes on a MetaHuman, and a face that you can add later.
- Live preview with one webcam; export to FBX, BVH and CSV.
- MCP tools for AI agents.
