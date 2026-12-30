# Copyright 2026 Leon Boussen. All Rights Reserved.
"""python -m mangomotion studio: record with phones and USB cameras at once. See docs/MULTICAM.md."""
import argparse
import ipaddress
import os


def _ip(text):
    return str(ipaddress.IPv4Address(text))


def _port(text):
    p = int(text)
    if not 0 <= p <= 65535:
        raise argparse.ArgumentTypeError("a port is 0..65535")
    return p


def add_args(p):
    p.add_argument("--takes-dir", required=True, help="folder that receives one folder per recording")
    p.add_argument("--port", type=_port, default=8443, help="HTTPS port for phones; the next free one if taken")
    p.add_argument("--control-port", type=_port, default=0, help="port on 127.0.0.1 for this PC (0 = any)")
    p.add_argument("--host", type=_ip, help="IP address phones must use (default: the adapter with internet)")
    p.add_argument("--stop-file")
    p.add_argument("--stdin-stop", action="store_true")
    p.add_argument("--open", action="store_true", help="open the control page in the browser")


def run(a):
    import asyncio

    from .devices import list_devices
    from .events import emit
    from .studio import usb
    from .studio.server import serve
    fake = os.environ.get("MANGOMOTION_FAKE_USB")
    if fake is not None:  # tests and demonstrations: no real camera is touched
        found, opener = usb.fake_cameras(fake)
        devices = lambda: found  # noqa: E731
    else:
        devices, opener = list_devices, usb.open_dshow

    def ready(st):
        if a.open:
            import webbrowser
            webbrowser.open(f"http://127.0.0.1:{st.control_port}/?token={st.token}")

    asyncio.run(serve(a, devices, opener, ready))
    emit("done", files=[])
