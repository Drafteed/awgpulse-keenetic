"""Offline checks for WARP address sampling and I1 profiles."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import re
import subprocess

data = Path(__file__).resolve().parents[1] / "files/opt/share/awgpulse"


def generate(option):
    return subprocess.check_output(
        ["awk", "-v", option, "-f", "generate.awk", "quic.txt", "quic-ozon.txt"], cwd=data, text=True
    ).splitlines()


pools = """8.6.112 8.34.70 8.34.146 8.35.211 8.39.125 8.39.204 8.39.214 8.47.69
162.159.192 162.159.195 188.114.96 188.114.97 188.114.98 188.114.99""".split()
for size in (1, 5, 256):
    ips = generate(f"count={size}")
    assert len(set(ips)) == len(ips) == 14 * size
    assert Counter(ip.rsplit(".", 1)[0] for ip in ips) == dict.fromkeys(pools, size)
    assert all(0 <= int(ip.split(".")[-1]) <= 255 for ip in ips)
print("WARP subnet sampling PASS")

profiles = ("dns", "stun", "sip-options", "sip-invite", "quic", "quic-ozon", "dns-icloud")
for kind in (*profiles, ""):
    values, packet, tail = generate(f"profile={kind}")[0].split('"')
    label, params = values.split(" ", 1)
    assert label in profiles and (not kind or label == kind)
    jc, low, high, *fixed = map(int, params.split())
    assert 4 <= jc <= 6 and 10 <= low <= 50 and 20 <= high - low <= 100
    assert fixed == [0, 0, 1, 2, 3, 4, 0, 0] and not tail
    assert re.fullmatch(r"(<(b 0x([a-f0-9]{2})+|r[cd]? [0-9]+)>)+", packet)
    chunks = [bytes.fromhex(s) for s in re.findall(r"<b 0x([a-f0-9]+)>", packet)]
    if label == "dns-icloud":
        reply = (bytes.fromhex("8580 0001 0001 0000 0000") + b"\x06icloud\x03com\x00"
                 + bytes.fromhex("0001 0001 c00c 0001 0001 0000105a 0004 4d583737"))
        assert packet == f"<r 2><b 0x{reply.hex()}>"
    if kind == "dns":
        pad = int.from_bytes(chunks[-1][-2:], "big")
        assert packet.startswith("<r 2>") and packet.endswith(f"<r {pad}>")
        assert 60 <= pad <= 180 and chunks[1].endswith(b"\0\0\1\0\1")
    if kind == "stun":
        assert chunks[0].endswith(bytes.fromhex("2112a442"))
        assert int.from_bytes(chunks[1][-2:], "big") in range(16, 33, 4)
    if kind == "sip-options":
        assert chunks[0].startswith(b"OPTIONS sip:") and chunks[-1].endswith(b"\r\n\r\n")
    if kind == "sip-invite":
        assert re.findall(r"<r[cd] \d+>", packet) == ["<rc 9>", "<rd 10>", "<rc 14>", "<rd 6>"]
        assert chunks[0].startswith(b"INVITE sip:bob@biloxi.com SIP/2.0\r\n")
        assert chunks[0].endswith(b";branch=z9hG4bK") and chunks[1].endswith(b";tag=")
        assert chunks[2] == b"\r\nCall-ID: " and chunks[3].endswith(b"CSeq: ")
        assert chunks[4].startswith(b" INVITE\r\n") and chunks[4].endswith(b"Content-Length: 0\r\n\r\n")
    if kind == "quic":
        assert packet in (data / "quic.txt").read_text().splitlines()
        assert chunks[0][1:5] == b"\0\0\0\1" and packet.endswith("<r 16>")
    if kind == "quic-ozon":
        assert len(packet) == 2506 and len(chunks[0]) == 1250
        assert sha256(chunks[0]).hexdigest() == "ece29c85a16192c914243a9e6598359ce07854659f0aeefef31e5e6a4afd5f95"
print("Random junk and I1 profiles PASS")
