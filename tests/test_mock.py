"""Run the real monitor with independent kernel and Keenetic state."""
import fcntl
import os
from pathlib import Path
import subprocess
import tempfile
import time

root = Path(__file__).resolve().parents[1]
src = (root / "files/opt/bin/warpscout-keenetic").read_text()
original = "188.114.97.14:2408"
other = "8.6.112.3:2408"
tail = ' "<r 32>" "<rd 8>" "<rc 12>" "<t><r 8>" "" 0 32 110 130 4 6 170 190 8 12 18 22 0 0'
baseline = '6 10 50 0 0 1 2 3 4 0 0 "<b 0xcafe>"' + tail

ndmc = r'''
case "$2" in
    "show interface Wireguard3")
        echo "public-key: warp="
        echo "enabled: yes"
        if [ "$MODE" = disabled ]; then echo "state: down"; else echo "state: up"; fi
        echo "remote-endpoint-address: 188.114.97.14"
        echo "remote-port: 2408"
        echo tick >> ticks;;
    "show running-config")
        echo "interface Wireguard3"
        [ ! -s asc ] || echo "  wireguard asc $(cat asc)"
        echo "  wireguard peer warp="
        echo "    endpoint $(cat config)"
        [ "$MODE" != multiple ] || echo "  wireguard peer extra=";;
    "interface Wireguard3 down") echo down >> actions;;
    "interface Wireguard3 up")
        echo up >> actions
        sed 's/warp.example/188.114.97.14/' config > live;;
    "interface Wireguard3 wireguard peer warp= endpoint "*)
        value=${2##* }
        if [ "$value" = "$NEW" ]; then
            case "$MODE" in
                reject) exit 1;;
                asc-mismatch) echo "6 10 50 0 0 1 2 3 4" > asc;;
            esac
        fi
        if [ "$MODE" = retry ] && [ "$value" = "$OLD" ] && [ ! -e retried ]; then
            touch retried; exit 1
        fi
        echo "set $value" >> actions
        echo "$value" > config;;
    "interface Wireguard3 wireguard asc "*)
        echo asc >> actions
        echo "${2#* asc }" > asc;;
    "system configuration save") echo save >> actions;;
    *) exit 1;;
esac
'''

wg = r'''
case "$*" in
    "show nwg3 peers") echo warp=;;
    "show nwg3 endpoints")
        if [ "$MODE" = mismatch ] && [ "$(cat config)" = "$NEW" ]; then
            echo "warp= $OLD"
        else echo "warp= $(cat live)"; fi;;
    "show nwg3 latest-handshakes")
        case "$MODE" in
            timeout) echo "warp= 0";;
            stale) echo "warp= 1";;
            alternate) case $(cat live) in *:854) echo "warp= 123";; *) echo "warp= 0";; esac;;
            *) echo "warp= 123";;
        esac;;
    "set nwg3 peer warp= endpoint "*)
        echo "wg $6" >> actions
        [ "$MODE" != error ] || exit 1
        echo "$6" > live;;
    *) exit 1;;
esac
'''

ping = r'''
if [ "$2" = eth3 ]; then
    [ "$MODE" != wan-down ] && { [ "$MODE" != wan-loss ] || [ ! -s actions ]; }
    exit $?
fi
[ "$2" = nwg3 ] || exit 1
case "$MODE" in
    healthy) exit 0;;
    real) grep -q ':2408$' live && ! grep -Fxq "$OLD" live;;
    transient) [ "$(wc -l <ticks)" -gt 3 ];;
    rollback|retry|unsupported|wan-loss|hostname|timeout) exit 1;;
    retune) [ "$(grep -cx asc actions)" -ge 2 ];;
    tune|stop-tune|basic) ! cmp -s asc oldasc;;
    alternate) [ "$(cat live)" = "8.6.112.3:854" ];;
    cache) [ "$(cat live)" = "8.39.204.151:2408" ];;
    post-fail) [ "$(cat live)" = "$NEW" ] && [ "$(cat config)" = "$OLD" ];;
    tune-fail|asc-mismatch)
        ! cmp -s asc oldasc && [ "$(cat live)" = "$NEW" ] || exit 1
        [ "$MODE" = asc-mismatch ] || [ "$(cat config)" = "$OLD" ];;
    second-fail)
        [ "$(cat live)" = "$NEW" ] || exit 1
        [ "$(cat config)" = "$OLD" ] || { [ ! -e checked ] && touch checked; };;
    *) [ "$(cat live)" = "$NEW" ];;
esac
'''

def check(mode):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)
        bins = path / "bin"
        bins.mkdir()
        (path / "share").symlink_to(root / "files/opt/share")
        run = path / "run/Wireguard3"
        run.mkdir(parents=True)
        for file in ("config", "live"):
            (path / file).write_text(original + "\n")
        if mode == "hostname":
            (path / "config").write_text("warp.example:2408\n")
        asc = baseline
        if mode == "basic":
            asc = "6 10 50 0 0 1 2 3 4"
        if mode in ("timeout", "tune-fail"):
            asc = '1 1 2 0 0 1 2 3 4 0 0 "" "" "" "" ""'
        if mode == "unsupported":
            asc = "6 10 50 1 2 3 4 5 6"
        if mode == "wg":
            asc = ""
        for file in ("asc", "oldasc"):
            (path / file).write_text(asc)
        for file in ("log", "actions", "ticks"):
            (path / file).touch()
        if mode == "cache":
            (run / "history").write_text("8.39.204.151:2408\n")
        if mode == "locked":
            lock = (run.parent / "recovery.lock").open("w")
            fcntl.flock(lock, fcntl.LOCK_EX)

        def mock(name, code):
            file = bins / name
            file.write_text("#!/bin/sh\n" + code)
            file.chmod(0o755)

        mock("ndmc", ndmc)
        mock("wg", wg)
        mock("ping", ping)
        mock("date", "echo 123")
        mock("ip", 'echo "$*" >> actions')
        mock("logger", 'echo "$*" >> log')
        mock("sleep", '''
case "$MODE:$1" in
    stop:1|stop-tune:1) touch waiting; exec /bin/sleep 30;;
esac
exec /bin/sleep 0.02''')
        mock("awk", '''
case "$*" in
    *count=*) if [ "$MODE" != real ]; then echo 8.6.112.3; exit; fi;;
esac
exec /usr/bin/awk "$@"''')
        monitor = src.replace("/opt", tmp).replace("/tmp/warpscout-keenetic", tmp + "/run")
        monitor = monitor.replace("/bin/ndmc", str(bins / "ndmc"))
        if mode == "timeout":
            # Each mocked wg trial advances the clock by 30 seconds.
            monitor = monitor.replace("cut -d. -f1 /proc/uptime", 'echo $(( $(grep -c "^wg " actions) * 30 ))')
        (path / "monitor").write_text(monitor)
        tune = mode in ("tune", "retune", "basic", "stop-tune", "unsupported", "timeout", "tune-fail", "asc-mismatch")
        (path / "test.conf").write_text(
            "TUNNEL=Wireguard3\nWAN=eth3\nPEER=warp=\nCHECK_INTERVAL=2\n"
            f"TUNE_ASC={'yes' if tune else 'no'}\nSAVE_CONFIG={'no' if mode=='no-save' else 'yes'}\n"
        )
        env = dict(os.environ, MODE=mode, OLD=original, NEW=other)
        proc = subprocess.Popen(["sh", "monitor", "./test.conf"], cwd=tmp, env=env)
        idle = mode in ("healthy", "disabled", "wan-down", "transient", "locked")
        success = mode in ("real", "recover", "no-save", "cache", "alternate", "wg", "tune", "retune", "basic")
        try:
            deadline = time.monotonic() + 6
            while time.monotonic() < deadline:
                log = (path / "log").read_text()
                if idle and len((path / "ticks").read_text().splitlines()) >= 8:
                    break
                if "Recovered " in log or "retry in" in log or (path / "waiting").exists():
                    break
                assert proc.poll() is None, (mode, log)
                time.sleep(0.01)
            else:
                raise AssertionError((mode, log))
        finally:
            proc.terminate()
            proc.wait(timeout=3)
            if mode == "locked":
                lock.close()
        actions = (path / "actions").read_text().splitlines()
        reasons = {
            "reject": f"ndmc failed to set endpoint {other}",
            "asc-mismatch": "Configured ASC differs from expected profile",
            "mismatch": f"Live endpoint {original}, expected {other}",
            "post-fail": f"No ping reply on nwg3 after applying {other} (check 1/2)",
            "tune-fail": f"No ping reply on nwg3 after applying {other} (check 1/2)",
            "second-fail": f"No ping reply on nwg3 after applying {other} (check 2/2)",
        }
        if mode in reasons:
            assert log.index(f"Applying {other}") < log.index(reasons[mode]) < log.index("Restoring "), log
            assert f"Restored pre-search configuration for {original}" in log
            assert "<b 0x" not in log
        if mode == "tune-fail":
            assert log.index("Trying new ASC parameters") < log.index(f"Applying {other}")
        if mode == "timeout":
            for phase in ("WARP endpoints", "ASC parameters"):
                assert log.count(f"Searching {phase} (up to 300s)") == 1, log
                assert log.count(f"Searching {phase}:") == 4, log
                assert f"Searching {phase}: 2 tried, last " in log and "240s left" in log
            assert "No working endpoint after 10 attempts" in log
            assert "Trying new ASC parameters: Jc=" in log and " I1=" in log
            assert "ASC search timed out after 10 endpoint attempts" in log
            assert "<b 0x" not in log
        if mode == "unsupported":
            assert "unsupported or missing ASC" in log
        if mode == "recover":
            assert "Searching WARP endpoints:" not in log and "ASC parameters" not in log
        final = (path / "config").read_text().strip()
        profile = (path / "asc").read_text().strip()
        assert final.replace("warp.example", "188.114.97.14") == (path / "live").read_text().strip(), (mode, actions)
        if idle or mode == "multiple":
            assert not actions, (mode, actions)
        elif success:
            assert ("save" in actions) == (mode != "no-save"), (mode, actions, log)
            assert final == (run / "history").read_text().splitlines()[0]
            assert actions[0] == "link set dev nwg3 down" and actions[2] == "link set dev nwg3 up"
            assert actions[1].startswith("wg ")
            if mode == "retune":
                assert actions.count("asc") == 2
            if mode == "real":
                assert final.endswith(":2408") and final != original
            elif mode == "cache":
                assert final == "8.39.204.151:2408"
            elif mode == "alternate":
                assert final.endswith(":854")
                assert [s.split(":")[-1] for s in actions if s.startswith("wg ")] == [
                    "2408", "500", "1701", "4500", "854"]
            elif tune:
                assert final == original and profile != asc
                assert profile.endswith(tail if mode != "basic" else ' "" "" "" ""')
            else:
                assert final == other and profile == asc
        else:
            expected = "warp.example:2408" if mode == "hostname" else original
            assert actions and final == expected and profile == asc, (mode, actions)
            assert "save" not in actions and not (run / "history").exists()
            if mode == "retry":
                assert (path / "retried").exists()
            if mode == "unsupported":
                assert "asc" not in actions
            if mode.startswith("stop"):
                assert (path / "waiting").exists()
        print(mode, "PASS", flush=True)


for case in ("hostname", "real", "healthy", "disabled", "transient", "wan-down", "locked", "multiple", "recover",
             "no-save", "cache", "wg", "alternate", "stale", "mismatch", "post-fail", "wan-loss",
             "reject", "asc-mismatch", "second-fail", "tune-fail",
             "rollback", "retry", "error", "stop", "unsupported", "basic", "tune", "retune", "stop-tune", "timeout"):
    check(case)
