"""Talks to the running editor's MCP server: handshake, tool list, MangoMotion toolset."""
import json, sys, time, urllib.request
URL = "http://127.0.0.1:8765/mcp"; sid = None; n = 0
def rpc(method, params=None, note=False):
    global sid, n
    body = {"jsonrpc": "2.0", "method": method}
    if params is not None: body["params"] = params
    if not note: n += 1; body["id"] = n
    h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-06-18"}
    if sid: h["Mcp-Session-Id"] = sid
    with urllib.request.urlopen(urllib.request.Request(URL, json.dumps(body).encode(), h), timeout=60) as r:
        sid = r.headers.get("Mcp-Session-Id") or sid; t = r.read().decode()
    if t.lstrip().startswith(("event:", "data:")): t = [l[5:] for l in t.splitlines() if l.startswith("data:")][-1]
    return json.loads(t) if t.strip() else None
for _ in range(int(sys.argv[1]) if len(sys.argv) > 1 else 1):
    try: r = rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "check", "version": "1"}}); break
    except OSError as e: err = e; time.sleep(2)
else: sys.exit(f"no server: {err}")
print("server:", r["result"]["serverInfo"]); rpc("notifications/initialized", {}, True)
print("tools:", [t["name"] for t in rpc("tools/list", {})["result"]["tools"]])
def call(name, **a): return rpc("tools/call", {"name": name, "arguments": a})
txt = json.dumps(call("list_toolsets")); print("MangoMotion listed:", "mangomotion" in txt.lower(), "| chars", len(txt))
for t in rpc("tools/list", {})["result"]["tools"]: print(t["name"], json.dumps(t["inputSchema"])[:300])
print("tracker_status ->", json.dumps(call("call_tool", toolset_name="mangomotion_ue.toolset.MangoMotionToolset", tool_name="tracker_status", arguments={}))[:400])
