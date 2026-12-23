"""Service lifecycle with two independent monitor processes."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
src = (root / "files/opt/etc/init.d/S99warpscout-keenetic").read_text()
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp)
    conf = path / "conf.d"
    conf.mkdir()
    run = path / "run"
    script = path / "monitor"
    script.write_text("""#!/bin/sh
if [ "$1" = --validate ]; then [ -s "$2" ]; exit $?; fi
trap 'exit 0' TERM INT
while :; do sleep 0.1; done
""")
    script.chmod(0o755)
    init = path / "init"
    init.write_text(src.replace("/opt/bin/warpscout-keenetic", str(script))
                        .replace("/opt/etc/warpscout/conf.d", str(conf))
                        .replace("/tmp/warpscout-keenetic", str(run)))
    for name in ("warp", "backup"):
        (conf / f"{name}.conf").write_text("valid\n")
    def service(action):
        return subprocess.check_output(["sh", str(init), action], text=True, timeout=10)
    try:
        (conf / "invalid.conf").touch()
        failed = subprocess.run(["sh", str(init), "start"], capture_output=True, text=True, timeout=10)
        assert failed.returncode == 1
        assert not (run / "invalid.pid").exists()
        (conf / "invalid.conf").unlink()
        assert service("check") == "backup: Running\nwarp: Running\n"
        pids = {p.name: p.read_text() for p in run.glob("*.pid")}
        assert len(pids) == 2 and len(set(pids.values())) == 2
        service("start")
        assert pids == {p.name: p.read_text() for p in run.glob("*.pid")}
        (conf / "backup.conf").unlink()
        service("restart")
        assert service("check") == "warp: Running\n"
        assert not (run / "backup.pid").exists()
        print("multi-monitor service lifecycle PASS")
    finally:
        service("stop")
        assert not list(run.glob("*.pid"))
