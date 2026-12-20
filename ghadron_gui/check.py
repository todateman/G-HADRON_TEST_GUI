"""接続の事前確認 (Windows / Ubuntu / macOS 共通)。読み取りだけで、ジンバルは動かさない。

終了コード: 0=正常  2=PC の IP 設定が必要  3=G-HADRON が応答しない
"""
from __future__ import annotations

import argparse
import ipaddress
import socket
import sys
import time

from .link import COMP_CAMERA, COMP_GIMBAL, COMP_PAYLOAD, DEFAULT_IP, DEFAULT_PORT, GHadronLink


def local_ip_for(ip: str) -> str | None:
    """ip 宛ての通信で使われる PC 側の IP。パケットは送らない。"""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect((ip, 9))
            return s.getsockname()[0]
        except OSError:
            return None


def same_subnet(a: str | None, b: str) -> bool:
    return a is not None and ipaddress.ip_address(a) in ipaddress.ip_network(f"{b}/24", strict=False)


def tcp_open(ip: str, port: int, timeout: float = 2) -> bool:
    try:
        with socket.create_connection((ip, port), timeout):
            return True
    except OSError:
        return False


def run(ip: str, port: int = DEFAULT_PORT, wait: float = 6) -> int:
    def show(ok, name, text):
        print(f"[{'OK' if ok else 'FAIL'}] {name}: {text}", flush=True)

    local = local_ip_for(ip)
    if not (same_subnet(local, ip) or ipaddress.ip_address(ip).is_loopback):
        net = ip.rsplit(".", 1)[0]
        show(False, "PC IP address", f"not on the same network as {ip} (current: {local or 'no route'})")
        print(f"     Set the wired adapter connected to the G-HADRON to {net}.100 / 255.255.255.0.")
        return 2
    show(True, "PC IP address", local)

    seen: dict[int, bool] = {}
    link = GHadronLink(lambda k, d: None)
    link.start(ip, port)
    end = time.monotonic() + wait
    comps = {COMP_GIMBAL: "Gimbal", COMP_CAMERA: "Camera", COMP_PAYLOAD: "Payload"}
    while time.monotonic() < end and len(seen) < len(comps):
        seen.update({c: True for c in comps if link.alive(c)})
        time.sleep(0.1)
    link.stop()
    for c, name in comps.items():
        show(c in seen, f"{name} link", "OK" if c in seen else f"no response (UDP {port})")
    for p, name in ((8554, "Video (RTSP)"), (8000, "Web UI")):
        ok = tcp_open(ip, p)
        show(ok, name, f"TCP {p} " + ("reachable" if ok else "unreachable"))
    if len(seen) == len(comps):
        return 0
    print("     Check power and cabling. The G-HADRON takes about a minute to respond after power-on.")
    return 3


def main():
    for s in (sys.stdout, sys.stderr):  # Windows のコンソールでも日本語で落ちないように
        if hasattr(s, "reconfigure"):
            s.reconfigure(errors="replace")
    ap = argparse.ArgumentParser(description="G-HADRON connection check")
    ap.add_argument("--ip", default=DEFAULT_IP)
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    a = ap.parse_args()
    sys.exit(run(a.ip, a.port))


if __name__ == "__main__":
    main()
