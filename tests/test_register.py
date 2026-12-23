"""Initial scanner account registration without loading a monitor config."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
src = (root / "files/opt/bin/warpscout-keenetic").read_text()
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp)
    (path / "bin").mkdir()
    wrapper = path / "bin/warpscout-keenetic"
    wrapper.write_text(src.replace("/opt", tmp))
    wrapper.chmod(0o755)
    account = path / "etc/warpscout/account.json"
    mock = path / "bin/warpscout"
    mock.write_text('#!/bin/sh\n[ "$1" = register ] && [ "$2" = -a ] || exit 42\nprintf "{\\"registered\\":true}\\n" > "$3"\n')
    mock.chmod(0o755)

    subprocess.run([str(wrapper), "register"], check=True)
    assert account.read_text() == '{"registered":true}\n'
    assert account.stat().st_mode & 0o777 == 0o600
    print("first registration PASS")

    mock.write_text("#!/bin/sh\nexit 42\n")
    subprocess.run([str(wrapper), "register"], check=True)
    assert account.read_text() == '{"registered":true}\n'
    print("existing account preserved PASS")

    account.unlink()
    assert subprocess.run([str(wrapper), "register"]).returncode == 42
    assert not account.exists()
    print("registration failure propagated PASS")
