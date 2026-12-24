"""Validate the static OPKG feed and the package payloads before publication."""
from pathlib import Path
import gzip
import hashlib
import io
import os
import tarfile

root = Path(__file__).resolve().parents[1]
dist = root / "dist"
version = os.environ.get("VERSION") or "0.0.0-dev"
name = "warpscout-keenetic"
architectures = {"all"}

def fields(stanza):
    return dict(line.split(": ", 1) for line in stanza.splitlines() if ": " in line and not line.startswith(" "))

index = (dist / "Packages").read_text()
assert gzip.decompress((dist / "Packages.gz").read_bytes()).decode() == index
packages = [fields(stanza) for stanza in index.strip().split("\n\n")]
assert len(packages) == len(architectures)
assert {package["Architecture"] for package in packages} == architectures
expected_files = set()
for package in packages:
    arch = package["Architecture"]
    assert package["Package"] == name and package["Version"] == version
    filename = f"{name}_{version}_{arch}.ipk"
    assert package["Filename"] == filename
    expected_files.add(filename)
    data = (dist / filename).read_bytes()
    assert len(data) == int(package["Size"])
    assert hashlib.sha256(data).hexdigest() == package["SHA256sum"]
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        assert package["Depends"] == "wireguard-tools, flock"
        payload = archive.extractfile("./data.tar.gz").read()
        with tarfile.open(fileobj=io.BytesIO(payload)) as files:
            assert "./opt/bin/warpscout" not in files.getnames()
            assert files.getmember(f"./opt/bin/{name}").mode == 0o755
            for asset in ("generate.awk", "quic.txt", "WARPSCOUT-LICENSE"):
                assert files.getmember(f"./opt/share/{name}/{asset}").size
        control_data = archive.extractfile("./control.tar.gz").read()
        with tarfile.open(fileobj=io.BytesIO(control_data)) as control:
            metadata = fields(control.extractfile("./control").read().decode())
            for key in ("Package", "Version", "Architecture", "Depends"):
                assert metadata[key] == package[key]
    print(f"{arch}: feed and package PASS")

assert {path.name for path in dist.glob("*.ipk")} == expected_files
assert version in (dist / "index.html").read_text()
for line in (dist / "SHA256SUMS").read_text().splitlines():
    digest, filename = line.split(maxsplit=1)
    assert hashlib.sha256((dist / filename).read_bytes()).hexdigest() == digest
print("OPKG repository PASS")
