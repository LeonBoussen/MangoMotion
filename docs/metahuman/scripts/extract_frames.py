"""python extract_frames.py VIDEO OUT_DIR   -> OUT_DIR/f_00000.png ..., prints fps and frame count. Needs opencv (tracker/.venv has it)."""
import os
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))).replace(os.sep, "/")
import cv2, sys, os
c=cv2.VideoCapture(sys.argv[1]); assert c.isOpened(), "cannot open video"; os.makedirs(sys.argv[2],exist_ok=True); i=0
assert not os.listdir(sys.argv[2]), "output directory must be empty"
while True:
    ok,f=c.read()
    if not ok: break
    cv2.imwrite(os.path.join(sys.argv[2],f"f_{i:05d}.png"),f); i+=1     # imwrite fails silently on non-ASCII paths
print(f"fps={c.get(cv2.CAP_PROP_FPS)} frames={i}")
