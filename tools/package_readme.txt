MANGO MOTION @VERSION@ for Unreal Engine 5.8 (Windows)
Turns videos, phones and USB cameras into body and face animation.

INSTALL
1. Close Unreal. Copy this folder, MangoMotion, to YourProject\Plugins\ (make the folder Plugins when it is not there).
2. Open the project. If Unreal does not turn the plugin on by itself: Edit > Plugins, search "Mango Motion", tick it, restart.
3. Open Window > Mango Motion. The first time the panel offers to set up the tracker: Python, its packages and the models,
   about 1 GB (3 GB with the NVIDIA extras), once per PC. Pick a folder with a short, simple path, such as D:\MangoMotion.

PHONES
Windows keeps phones out until you allow them once: double-click allow_phones.bat in Content\Python\Tracker of this folder.
remove_phone_access.bat next to it undoes that.

PROBLEMS
The panel says what is wrong and what to do. Guide, source and help: https://github.com/LeonBoussen/MangoMotion

REMOVE
Delete this folder from Plugins, and the tracker folder that you picked.
