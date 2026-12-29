"""Contact sheets of the demo stills."""
import os
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))).replace(os.sep, "/")
import cv2, glob, numpy as np
for k in ("body", "face"):
    im = [cv2.resize(cv2.imread(f), (480, 360)) for f in sorted(glob.glob(f"{ROOT}/renders/{k}_*.png"))][:6]
    if len(im) == 6: cv2.imwrite(f"{ROOT}/renders/sheet_{k}.jpg", np.vstack([np.hstack(im[:3]), np.hstack(im[3:])]))
