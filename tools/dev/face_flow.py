# Copyright 2026 Leon Boussen. All Rights Reserved.
"""Presses the buttons of the face layer in the editor that face_check.bat opened. Pictures and the result go to _scratch/unreal/face_*."""
import base64, ctypes, json, os, re, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); W = os.path.dirname(os.path.dirname(HERE)).replace(os.sep, "/") + "/_scratch/unreal/"
sys.argv = ["x", "40"]; exec(open(HERE + "/mcp_check.py").read().split("txt = json.dumps")[0].replace("8765", "8766"), globals())
def tool(n, **a): return call("call_tool", toolset_name="SlateInspectorToolset.SlateInspectorToolset", tool_name=n, arguments=a)
def text(r): return json.loads(r["result"]["content"][0]["text"]).get("returnValue")
def snap(): return text(tool("Snapshot", Ref="", MaxDepth=60, bIncludeSourceLocations=False))
def windows(): return re.split(r"(?m)^(?=window)", snap())
def area(title="Mango Motion"): return next((p for p in windows() if re.match(r'window "[^"]*' + title, p)), "")
T0 = time.time(); log = lambda m: print(f"{time.time() - T0:5.1f} {m}", flush=True)
def shot(name, title="Mango Motion"):
    r = re.match(r"window[^\n]*\[ref=(\w+)\]", area(title)).group(1); k = re.search(r"[A-Za-z0-9+/=]{5000,}", json.dumps(tool("Screenshot", Ref=r)))
    if k: open(W + f"face_{name}.png", "wb").write(base64.b64decode(k.group(0)))
def click(label, where=None):
    f = re.findall(label + r"[^\n]*?\[ref=(\w+)\]", where or area())
    if not f: open(W + "face_tree.txt", "w", encoding="utf-8").write(snap()); raise SystemExit(f"FAIL not found: {label}")
    tool("Hover", Ref=f[0]); time.sleep(.15)      # like a hand: Slate can lose a click that comes in the same frame as the jump
    log(f"click {label}: {text(tool('Click', Ref=f[0], Button='left', DoubleClick=False))}")
def until(pat, limit, what):
    end = time.time() + limit
    while time.time() < end:
        a = area()
        if re.search(pat, a): log(what); return a
        time.sleep(.3)
    shot("timeout"); open(W + "face_tree.txt", "w", encoding="utf-8").write(area()); raise SystemExit(f"FAIL timeout: {what}")
def aside(title, x, y, w, h):
    """Moves a window of this editor: one that covers the panel would catch the clicks."""
    from ctypes import wintypes as T
    u = ctypes.windll.user32
    def each(hw, _):
        t = ctypes.create_unicode_buffer(200); u.GetWindowTextW(hw, t, 200); c = ctypes.create_unicode_buffer(99); u.GetClassNameW(hw, c, 99)
        if c.value == "UnrealWindow" and t.value.startswith(title): log(f"moved {t.value}"); u.SetWindowPos(hw, 0, x, y, w, h, 0x0014)
        return True
    u.EnumWindows(ctypes.WINFUNCTYPE(T.BOOL, T.HWND, T.LPARAM)(each), 0); time.sleep(.6)
layers = lambda: json.load(open(W + "face_layers.json"))
def lines(pat): return [l.strip()[:230] for l in area().splitlines() if re.search(pat, l)]
if __name__ == "__main__":
    aside("Sequencer", 0, 0, 640, 400); aside("Mango Motion", 680, 5, 1060, 1010); tool("Observe", Ref="", MaxDepth=60); until("Add . replace face layer|Show code for the phone", 20, "panel is drawn"); before = layers(); "Show code for the phone" in area() or click('button "Add / replace face layer"'); time.sleep(1); shot("1_open"); log(lines("Face layer|What films|LS_|Record with|Show code"))
    a = area(); k = a.index('"Record with a phone"'); click(re.escape(a[:k].splitlines()[-2].strip().split(" [pos")[0]), a[a[:k].rindex("combobox"):]); time.sleep(1); shot("2_menu", "")
    menu = [p for p in windows() if "Use a video file" in p][-1]; log([l.strip()[:80] for l in menu.splitlines() if re.search("Record with|Use a|Existing", l)])
    click(r'"Record with (?!a phone)', menu); time.sleep(1); click('button "Turn camera on"'); until(r"Ready\. Press Record face", 30, "camera is ready"); time.sleep(1.5); shot("3_ready")
    click('button "Record face"'); until(r"Recording: \d", 20, "recording"); time.sleep(1); seen = layers(); shot("4_recording"); log(f"cutscene plays along: {seen['playing']} at frame {seen['time']}")
    until(r"Working|Added", 20, "stopped by itself at the end of the cutscene"); a = until(r"Added |No face|could not|error|Error", 90, "finished"); shot("5_added"); log(lines("Added |No face|could not|rror"))
    time.sleep(2); after = layers(); log(after); ok = after.get("Face", [""])[0] == "AS_FaceFlow_Face" and after["Body"] == before["Body"] and seen["playing"] and abs(after["Face"][1]) < 1
    click('button "Close"'); time.sleep(3); log(f"recorder closed: {'Face layer' not in area()}, cameras off: {'Cameras are off' in area()}"); print("FACE FLOW", "PASS" if ok else "FAIL")
