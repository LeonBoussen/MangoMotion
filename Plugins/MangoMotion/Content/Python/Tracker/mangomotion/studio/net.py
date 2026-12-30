# Copyright 2026 Leon Boussen. All Rights Reserved.
"""Which address phones must use. Reads settings only, changes nothing."""
import ctypes
import re
import socket
import struct
import sys
from ctypes import POINTER, c_int, c_ubyte, c_uint32, c_uint64, c_void_p, c_wchar_p

VIRTUAL = re.compile(r"virtual|vmware|hyper-v|vethernet|wsl|docker|tap-|\btun\b|vpn|wireguard|bluetooth|loopback|tailscale|"
                     r"zerotier|hamachi", re.I)


class _Addr(ctypes.Structure):  # IP_ADAPTER_UNICAST_ADDRESS and IP_ADAPTER_GATEWAY_ADDRESS start the same way
    pass


_Addr._fields_ = [("len", c_uint32), ("flags", c_uint32), ("next", POINTER(_Addr)), ("sockaddr", c_void_p),
                  ("salen", c_int)]


class _Adapter(ctypes.Structure):
    pass


_Adapter._fields_ = [
    ("len", c_uint32), ("index", c_uint32), ("next", POINTER(_Adapter)), ("name", c_void_p),
    ("unicast", POINTER(_Addr)), ("anycast", c_void_p), ("multicast", c_void_p), ("dns", c_void_p),
    ("suffix", c_wchar_p), ("description", c_wchar_p), ("friendly", c_wchar_p), ("mac", c_ubyte * 8),
    ("maclen", c_uint32), ("flags", c_uint32), ("mtu", c_uint32), ("iftype", c_uint32), ("status", c_int),
    ("index6", c_uint32), ("zones", c_uint32 * 16), ("prefix", c_void_p), ("tx", c_uint64), ("rx", c_uint64),
    ("wins", c_void_p), ("gateway", POINTER(_Addr)), ("metric", c_uint32)]


def _ips(node):
    out = []
    while node:
        a = node.contents
        if a.sockaddr:
            raw = ctypes.string_at(a.sockaddr, 8)
            if struct.unpack("<H", raw[:2])[0] == socket.AF_INET:
                out.append(socket.inet_ntoa(raw[4:8]))
        node = a.next
    return out


def adapters():
    """[{"ip","name","description","gateway","metric","virtual","wifi"}] of the active IPv4 adapters."""
    if sys.platform != "win32":
        return []
    fn, size = ctypes.windll.iphlpapi.GetAdaptersAddresses, c_uint32(32768)
    for _ in range(4):
        buf = ctypes.create_string_buffer(size.value)
        rc = fn(socket.AF_INET, 0x80 | 0x2 | 0x4 | 0x8, None, buf, ctypes.byref(size))  # gateways, no any/multi/dns
        if rc != 111:  # ERROR_BUFFER_OVERFLOW
            break
    if rc:
        return []
    out, node = [], ctypes.cast(buf, POINTER(_Adapter))
    while node:
        a = node.contents
        if a.status == 1 and a.iftype != 24:
            text = f"{a.friendly} {a.description}"
            for ip in _ips(a.unicast):
                out.append({"ip": ip, "name": a.friendly or "", "description": a.description or "",
                            "gateway": (_ips(a.gateway) or [None])[0], "metric": a.metric,
                            "virtual": bool(VIRTUAL.search(text)), "wifi": a.iftype == 71})
        node = a.next
    return out


def pick(found):
    """Best adapter for phones: a real one with a default gateway, then any with a gateway, then any real one."""
    usable = [a for a in found if not a["ip"].startswith(("127.", "0."))]
    return min(usable, default=None, key=lambda a: (a["ip"].startswith("169.254."), a["virtual"], not a["gateway"],
                                                    a["metric"]))


def lan_ip():
    best = pick(adapters())
    if best:
        return best["ip"]
    try:  # a UDP connect only asks the routing table, nothing is sent
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 9))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
