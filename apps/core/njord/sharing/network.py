"""Which network this computer is on, and whether it is the household's home network.

Read from the system's own commands (no extra permission: the Wi-Fi name would need location
access on macOS). Home is recognised by the router's hardware address as well as the address range,
because many homes, cafés and offices use the same range (192.168.1.0/24).
"""

import ipaddress
import platform
import re
import socket
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass

Runner = Callable[[list[str]], str]


@dataclass(frozen=True)
class HomeNetwork:
    address: str  # this computer's address on it
    prefix: int  # the network's prefix length (24 for 255.255.255.0)
    gateway_mac: str  # the router's hardware address, lower case, colon separated


def _nudge(gateway: str) -> None:
    """One empty UDP datagram to the router's discard port, so the system looks up its hardware
    address again (the entry expires after a few minutes without traffic). Nothing listens."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.sendto(b"", (gateway, 9))


def _run(args: list[str]) -> str:
    done = subprocess.run(args, capture_output=True, text=True, timeout=5, check=False)
    return done.stdout


def parse_macos_default_route(text: str) -> tuple[str, str]:
    gateway = re.search(r"^\s*gateway:\s*(\S+)", text, re.M)
    interface = re.search(r"^\s*interface:\s*(\S+)", text, re.M)
    if not gateway or not interface:
        raise ValueError("no default route")
    return gateway.group(1), interface.group(1)


def parse_macos_ifconfig(text: str) -> tuple[str, int]:
    found = re.search(r"^\s*inet (\d+\.\d+\.\d+\.\d+) netmask 0x([0-9a-f]{8})", text, re.M)
    if not found:
        raise ValueError("no IPv4 address")
    return found.group(1), bin(int(found.group(2), 16)).count("1")


def parse_windows_routes(text: str) -> tuple[str, str, int]:
    """(gateway, this computer's address, prefix) from `route print -4`."""
    rows = [line.split() for line in text.splitlines()]
    routes = [r for r in rows if len(r) == 5 and r[0][0].isdigit()]
    default = next((r for r in routes if r[0] == "0.0.0.0" and r[1] == "0.0.0.0"), None)
    if default is None:
        raise ValueError("no default route")
    gateway, address = default[2], default[3]
    on_link = [
        r
        for r in routes
        if r[2] == "On-link"
        and r[3] == address
        and r[1] not in ("255.255.255.255",)
        and ipaddress.ip_address(address) in ipaddress.ip_network(f"{r[0]}/{r[1]}", strict=False)
        and r[0] != "0.0.0.0"
    ]
    if not on_link:
        raise ValueError("no network for the default route")
    prefix = max(ipaddress.ip_network(f"{r[0]}/{r[1]}", strict=False).prefixlen for r in on_link)
    return gateway, address, prefix


def _normal_mac(raw: str) -> str:
    parts = re.split(r"[:-]", raw)
    return ":".join(p.zfill(2).lower() for p in parts)


def parse_arp(text: str, ip: str) -> str | None:
    """The hardware address `arp` shows for `ip` (macOS `at 2:0:5e:…`, Windows `02-00-5e-…`)."""
    mac = r"([0-9a-fA-F]{1,2}(?:[:-][0-9a-fA-F]{1,2}){5})"
    pattern = rf"(?:\({re.escape(ip)}\) at|^\s*{re.escape(ip)}\s+)\s*{mac}"
    found = re.search(pattern, text, re.M)
    return _normal_mac(found.group(1)) if found else None


def current_network(
    run: Runner = _run,
    system: str | None = None,
    nudge: Callable[[str], None] = _nudge,
    wait: float = 0.3,
) -> HomeNetwork | None:
    """This computer's network now, or None when it has none (or it cannot be read)."""
    system = system or platform.system()
    try:
        if system == "Windows":
            gateway, address, prefix = parse_windows_routes(run(["route", "print", "-4"]))
            arp = ["arp", "-a", gateway]
        else:
            gateway, interface = parse_macos_default_route(run(["route", "-n", "get", "default"]))
            address, prefix = parse_macos_ifconfig(run(["ifconfig", interface]))
            # `arp -n <ip>` misses entries scoped to an interface (the router's usually is).
            arp = ["arp", "-an"]
        mac = parse_arp(run(arp), gateway)
        if mac is None:  # the entry expired: refresh it and ask once more
            nudge(gateway)
            time.sleep(wait)
            mac = parse_arp(run(arp), gateway)
    except OSError, ValueError, subprocess.SubprocessError:
        return None
    if mac is None:
        return None
    return HomeNetwork(address=address, prefix=prefix, gateway_mac=mac)


def same_home(saved: HomeNetwork, now: HomeNetwork) -> bool:
    """Same router, and an address inside the network sharing was turned on in."""
    if saved.gateway_mac != now.gateway_mac:
        return False
    network = ipaddress.ip_network(f"{saved.address}/{saved.prefix}", strict=False)
    return ipaddress.ip_address(now.address) in network
