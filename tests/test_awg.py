"""Offline checks for WARPSCOUT sampling and all four find-junk profiles."""
from collections import Counter
from pathlib import Path
import re
import subprocess

data = Path(__file__).resolve().parents[1] / "files/opt/share/warpscout-keenetic"


def generate(option):
    return subprocess.check_output(
        ["awk", "-v", option, "-f", "generate.awk", "quic.txt"], cwd=data, text=True
    ).splitlines()


pools = """8.6.112 8.34.70 8.34.146 8.35.211 8.39.125 8.39.204 8.39.214 8.47.69
162.159.192 162.159.195 188.114.96 188.114.97 188.114.98 188.114.99""".split()
for size in (1, 5, 256):
    ips = generate(f"count={size}")
    assert len(set(ips)) == len(ips) == 14 * size
    assert Counter(ip.rsplit(".", 1)[0] for ip in ips) == dict.fromkeys(pools, size)
    assert all(0 <= int(ip.split(".")[-1]) <= 255 for ip in ips)
print("WARP subnet sampling PASS")

for kind in ("dns", "stun", "sip", "quic", ""):
    values, packet, tail = generate(f"profile={kind}")[0].split('"')
    label, params = values.split(" ", 1)
    assert label in ("dns", "stun", "sip", "quic") and (not kind or label == kind)
    jc, low, high, *fixed = map(int, params.split())
    assert 4 <= jc <= 6 and 10 <= low <= 50 and 20 <= high - low <= 100
    assert fixed == [0, 0, 1, 2, 3, 4, 0, 0] and not tail
    assert re.fullmatch(r"(<(b 0x([a-f0-9]{2})+|r[cd]? [0-9]+)>)+", packet)
    chunks = [bytes.fromhex(s) for s in re.findall(r"<b 0x([a-f0-9]+)>", packet)]
    if kind == "dns":
        pad = int.from_bytes(chunks[-1][-2:], "big")
        assert packet.startswith("<r 2>") and packet.endswith(f"<r {pad}>")
        assert 60 <= pad <= 180 and chunks[1].endswith(b"\0\0\1\0\1")
    if kind == "stun":
        assert chunks[0].endswith(bytes.fromhex("2112a442"))
        assert int.from_bytes(chunks[1][-2:], "big") in range(16, 33, 4)
    if kind == "sip":
        assert chunks[0].startswith(b"OPTIONS sip:") and chunks[-1].endswith(b"\r\n\r\n")
    if kind == "quic":
        assert packet in (data / "quic.txt").read_text().splitlines()
        assert chunks[0][1:5] == b"\0\0\0\1" and packet.endswith("<r 16>")
print("Random junk and I1 profiles PASS")
