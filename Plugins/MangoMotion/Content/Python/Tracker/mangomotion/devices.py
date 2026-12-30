# Copyright 2026 Leon Boussen. All Rights Reserved.
"""Camera names through the DirectShow device enumerator. Only the registry entries are read: no camera is
opened, so no light goes on. The order equals cv2.VideoCapture(index, cv2.CAP_DSHOW)."""
import ctypes
import sys
import uuid
from ctypes import POINTER, byref, c_long, c_ulong, c_void_p, c_wchar_p


def _guid(s):
    return (ctypes.c_byte * 16)(*[b - 256 if b > 127 else b for b in uuid.UUID(s).bytes_le])


def _call(obj, index, *args, types=()):
    vt = ctypes.cast(obj, POINTER(POINTER(c_void_p))).contents
    return ctypes.WINFUNCTYPE(c_long, c_void_p, *types)(vt[index])(obj, *args)


class _Variant(ctypes.Structure):
    _fields_ = [("vt", ctypes.c_ushort), ("r", ctypes.c_ushort * 3), ("val", c_void_p), ("pad", c_void_p)]


def list_devices():
    if sys.platform != "win32":
        return []
    ole, oleaut = ctypes.OleDLL("ole32"), ctypes.WinDLL("oleaut32")
    hr = ctypes.windll.ole32.CoInitializeEx(None, 0)
    P, out = POINTER(c_void_p), []
    dev, enum = c_void_p(), c_void_p()
    try:
        ole.CoCreateInstance(byref(_guid("62BE5D10-60EB-11d0-BD3B-00A0C911CE86")), None, 1,
                             byref(_guid("29840822-5B84-11D0-BD3B-00A0C911CE86")), byref(dev))
        # ICreateDevEnum::CreateClassEnumerator(CLSID_VideoInputDeviceCategory); S_FALSE = no cameras
        rc = _call(dev, 3, byref(_guid("860BB310-5D01-11d0-BD3B-00A0C911CE86")), byref(enum), 0,
                   types=(c_void_p, P, c_ulong))
        while rc == 0 and enum:
            mon, got = c_void_p(), c_ulong()
            if _call(enum, 3, 1, byref(mon), byref(got), types=(c_ulong, P, POINTER(c_ulong))) != 0:
                break
            name, bag = "", c_void_p()
            # IMoniker::BindToStorage(IPropertyBag) reads properties only
            if _call(mon, 9, None, None, byref(_guid("55272A00-42CB-11CE-8135-00AA004BB851")), byref(bag),
                     types=(c_void_p, c_void_p, c_void_p, P)) == 0:
                v = _Variant()
                if _call(bag, 3, "FriendlyName", byref(v), None, types=(c_wchar_p, c_void_p, c_void_p)) == 0:
                    if v.vt == 8 and v.val:
                        name = ctypes.wstring_at(v.val)
                    oleaut.VariantClear(byref(v))
                _call(bag, 2)
            _call(mon, 2)
            out.append({"index": len(out), "name": name or f"Camera {len(out)}"})
    finally:
        for o in (enum, dev):
            if o:
                _call(o, 2)
        if hr >= 0:
            ctypes.windll.ole32.CoUninitialize()
    return out
