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
if [ "$1" = --validate ]; then [ -s "$2" ] && sed -n 's/^TUNNEL=//p' "$2"; exit $?; fi
case "$1" in */broken.conf) exit 1;; esac
trap 'exit 0' TERM INT
while :; do sleep 0.1; done
""")
    script.chmod(0o755)
    init = path / "init"
    init.write_text(src.replace("/opt/bin/warpscout-keenetic", str(script))
                        .replace("/opt/etc/warpscout/conf.d", str(conf))
                        .replace("/tmp/warpscout-keenetic", str(run)))
    for name, tunnel in (("warp", "Wireguard0"), ("backup", "Wireguard3")):
        (conf / f"{name}.conf").write_text(f"TUNNEL={tunnel}\n")
    def service(action):
        return subprocess.check_output(["sh", str(init), action], text=True, timeout=10)
    try:
        assert service("status").splitlines() == [
            "Not monitoring Wireguard3 (backup.conf)",
            "Not monitoring Wireguard0 (warp.conf)",
        ]
        (conf / "invalid.conf").touch()
        failed = subprocess.run(["sh", str(init), "start"], capture_output=True, text=True, timeout=10)
        assert failed.returncode == 1
        assert failed.stdout.splitlines() == [
            "Started monitoring Wireguard3 (backup.conf)",
            "Started monitoring Wireguard0 (warp.conf)",
        ]
        assert not (run / "invalid.pid").exists()
        (conf / "invalid.conf").unlink()
        assert service("status") == service("check") == (
            "Monitoring Wireguard3 (backup.conf)\nMonitoring Wireguard0 (warp.conf)\n"
        )
        pids = {p.name: p.read_text() for p in run.glob("*.pid")}
        assert len(pids) == 2 and len(set(pids.values())) == 2
        service("start")
        assert pids == {p.name: p.read_text() for p in run.glob("*.pid")}
        (conf / "backup.conf").unlink()
        assert service("restart").splitlines() == [
            "Stopped monitoring backup.conf",
            "Stopped monitoring Wireguard0 (warp.conf)",
            "Started monitoring Wireguard0 (warp.conf)",
        ]
        assert service("check") == "Monitoring Wireguard0 (warp.conf)\n"
        assert not (run / "backup.pid").exists()
        (conf / "broken.conf").write_text("TUNNEL=Wireguard5\n")
        failed = subprocess.run(["sh", str(init), "start"], capture_output=True, text=True, timeout=10)
        assert failed.returncode == 1 and not failed.stdout
        assert "Failed to start monitoring Wireguard5 (broken.conf)" in failed.stderr
        assert "warpscout-keenetic logs" in failed.stderr
        assert not (run / "broken.pid").exists()
        (conf / "broken.conf").unlink()
        assert service("stop") == "Stopped monitoring Wireguard0 (warp.conf)\n"
        # A stuck monitor must prevent restart without losing its PID.
        init.write_text(init.read_text().replace("remaining=15", "remaining=1"))
        script.write_text("#!/bin/sh\ntrap '' TERM\necho ready\nwhile :; do sleep 0.1; done\n")
        with subprocess.Popen([str(script), str(conf / "warp.conf")], stdout=subprocess.PIPE) as stuck:
            try:
                assert stuck.stdout.readline() == b"ready\n"
                (run / "warp.pid").write_text(str(stuck.pid))
                failed = subprocess.run(["sh", str(init), "restart"], capture_output=True, text=True, timeout=4)
                assert failed.returncode == 1 and "Timed out" in failed.stderr
                assert (run / "warp.pid").read_text() == str(stuck.pid)
            finally:
                stuck.kill()
        (conf / "warp.conf").write_text(f"TUNNEL='Wireguard7' # changed\ntouch {path}/executed\n")
        (run / "warp.pid").write_text("invalid\n")
        assert service("status") == "Not monitoring Wireguard7 (warp.conf)\n"
        assert service("stop") == ""
        assert not (path / "executed").exists()
        print("multi-monitor service lifecycle PASS")
    finally:
        service("stop")
        assert not list(run.glob("*.pid"))
