"""Run the real monitor with independent kernel and Keenetic state."""
import fcntl
import os
from pathlib import Path
import subprocess
import tempfile
import time

root = Path(__file__).resolve().parents[1]
src = (root / "files/opt/bin/awgpulse").read_text()
template = (root / "files/opt/etc/awgpulse/conf.d/warp.conf").read_text()
original = "188.114.97.14:2408"
other = "8.6.112.3:2408"
tail = ' "<r 32>" "<rd 8>" "<rc 12>" "<t><r 8>" "" 0 32 110 130 4 6 170 190 8 12 18 22 0 0'
baseline = '6 10 50 0 0 1 2 3 4 0 0 "<b 0xcafe>"' + tail

ndmc = r'''
case "$2" in
    "show interface Wireguard3")
        echo "public-key: warp="
        echo "enabled: yes"
        if [ "$MODE" = disabled ] || { [ "$MODE" = slow-up ] && [ "$(cat config)" = "$NEW" ] && [ "$(cat clock)" -lt 3 ]; }; then
            echo "state: down"
        else echo "state: up"; fi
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
            stale|manual-asc-fail) echo "warp= 1";;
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
    recover|slow|slow-up|post-fail|post-next|post-tune|tune-fail)
        if [ "$(cat config)" = "$NEW" ] && [ "$(cat live)" = "$NEW" ]; then
            echo "$6 $7" >> confirmations
            case "$MODE" in
                slow) [ "$(cat clock)" -lt 8 ] || exit 0;;
                recover|slow-up) exit 0;;
            esac
            echo $(( $(cat clock) + $6 )) > clock
            exit 1
        fi
        [ "$(cat live)" != "$NEW" ] || echo "$6" >> probes;;
esac
case "$MODE" in
    healthy|manual-ip|manual-asc|manual-asc-fail|manual-busy|manual-same|manual-plain) exit 0;;
    manual-ip-fail) [ "$(cat live)" = "$OLD" ];;
    real) grep -q ':2408$' live && ! grep -Fxq "$OLD" live;;
    transient) [ "$(wc -l <ticks)" -gt 3 ];;
    rollback|retry|unsupported|wan-loss|hostname|timeout) exit 1;;
    retune) [ "$(grep -cx asc actions)" -ge 2 ];;
    post-next) [ "$(cat live)" = "$NEW" ] || [ "$(cat live)" = "203.0.113.12:51820" ];;
    post-tune) [ "$(cat live)" = "$NEW" ] || ! cmp -s asc oldasc;;
    tune|basic|custom-asc) ! cmp -s asc oldasc;;
    fixed) [ "$(cat live)" = "203.0.113.12:51820" ];;
    hosts) [ "$(cat live)" = "203.0.113.12:443" ];;
    stop-tune) [ "$(grep -cx down actions)" -eq 1 ];;
    alternate) [ "$(cat live)" = "8.6.112.3:854" ];;
    cache) [ "$(cat live)" = "8.39.204.151:2408" ];;
    stop) [ "$(cat live)" = "$NEW" ] && [ "$(cat config)" = "$OLD" ];;
    tune-fail|asc-mismatch)
        ! cmp -s asc oldasc && [ "$(cat live)" = "$NEW" ] || exit 1
        [ "$MODE" = asc-mismatch ] || [ "$(cat config)" = "$OLD" ];;
    *) [ "$(cat live)" = "$NEW" ];;
esac
'''

def check(mode, **timers):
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
            asc = "6 10 50 1 2 3 4 5"
        if mode == "custom-asc":
            asc = '3 15 37 31 52 128-200 300 400 500 11 22 "<r 12>"' + tail
        if mode in ("wg", "manual-plain"):
            asc = ""
        for file in ("asc", "oldasc"):
            (path / file).write_text(asc)
        for file in ("log", "actions", "ticks"):
            (path / file).touch()
        (path / "clock").write_text("0")
        if mode == "cache":
            (run / "history").write_text("203.0.113.1:2408\n8.39.204.151:9\n8.39.204.151:2408\n")
        if mode in ("fixed", "custom-asc"):
            (run / "history").write_text(f"{original}\n203.0.113.12:443\n")
        if mode == "timeout":
            (run / "history").write_text(f"{other}\n8.39.204.151:2408\n")
        if mode in ("locked", "manual-busy"):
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
if [ "$1" != 2 ]; then echo $(( $(cat clock) + $1 )) > clock; fi
exec /bin/sleep 0.02''')
        mock("awk", '''
case "$*" in
    *quic-full-2.txt)
        case "$MODE" in
            tune) set -- -v profile=quic-full-1 "$@";;
            basic) set -- -v profile=sip-invite "$@";;
            manual-asc) set -- -v profile=quic-full-2 "$@";;
        esac;;
esac
exec /usr/bin/awk "$@"''')
        monitor = src.replace("/opt", tmp).replace("/tmp/awgpulse", tmp + "/run")
        monitor = monitor.replace("/bin/ndmc", str(bins / "ndmc"))
        if mode in ("timeout", "retune"):
            # Each mocked wg trial advances the clock by 30 seconds.
            monitor = monitor.replace("cut -d. -f1 /proc/uptime", 'echo $(( $(grep -c "^wg " actions) * 30 ))')
        elif mode in ("recover", "slow", "slow-up", "post-fail", "post-next", "post-tune", "tune-fail", "mismatch", "manual-asc-fail"):
            monitor = monitor.replace("cut -d. -f1 /proc/uptime", "cat clock")
        (path / "monitor").write_text(monitor)
        tune = mode in ("tune", "retune", "basic", "stop-tune", "unsupported", "timeout", "post-tune", "tune-fail", "asc-mismatch", "custom-asc")
        targets = 'ENDPOINTS="8.6.112.3 188.114.97.14"\nPORTS="2408 500 1701 4500"\n'
        if mode in ("real", "cache", "timeout"):
            targets = template
        if mode == "alternate":
            targets = 'ENDPOINTS=8.6.112.3\nPORTS="2408 500 1701 4500"\nFALLBACK_PORTS=854\n'
        if mode == "fixed":
            targets = 'ENDPOINTS="203.0.113.11:8443 203.0.113.12:51820"\nPORTS=443\n'
        if mode == "post-next":
            targets = f'ENDPOINTS="{other} 203.0.113.12:51820"\n'
        if mode == "post-fail":
            targets = "ENDPOINTS=8.6.112.3/32\nPORTS=2408\n"
        if mode == "hosts":
            targets = 'ENDPOINTS="203.0.113.11 203.0.113.12"\nPORTS=500\nFALLBACK_PORTS=443\n'
        if mode == "custom-asc":
            targets = 'ENDPOINTS="203.0.113.12:51820"\n'
        if mode.startswith("manual-"):
            targets = 'ENDPOINTS="188.114.97.14:500 188.114.97.14:2408'
            targets += '"\n' if mode == "manual-same" else ' 8.6.112.3:2408"\n'
            tune = mode == "manual-ip-fail"
        (path / "test.conf").write_text(
            targets + "TUNNEL_INTERFACE=Wireguard3\nWAN_INTERFACE=eth3\nPEER_PUBLIC_KEY=warp=\nHEALTH_CHECK_INTERVAL=2\n"
            f"AUTO_TUNE_ASC={'yes' if tune else 'no'}\nSAVE_ROUTER_CONFIG={'no' if mode=='no-save' else 'yes'}\n"
            + "".join(f"{key}={value}\n" for key, value in timers.items())
        )
        env = dict(os.environ, MODE=mode, OLD=original, NEW=other)
        if mode.startswith("manual-"):
            conf = path / "etc/awgpulse/conf.d"
            conf.mkdir(parents=True)
            change_asc = mode in ("manual-asc", "manual-asc-fail", "manual-plain")
            args = ["force-asc", "backup"] if change_asc else ["force-ip"]
            (path / "test.conf").rename(conf / ("backup.conf" if change_asc else "warp.conf"))
            (run / "history").write_text(original + "\n")
            with (run / "monitor.lock").open("w") as monitor_lock:
                fcntl.flock(monitor_lock, fcntl.LOCK_EX)
                result = subprocess.run(["sh", "monitor", *args], cwd=tmp, env=env, text=True,
                                        capture_output=True, timeout=6)
            actions = (path / "actions").read_text().splitlines()
            success = mode in ("manual-ip", "manual-asc")
            assert (result.returncode == 0) == success, (mode, actions, result.stderr)
            assert ("save" in actions) == success
            expected = other if mode == "manual-ip" else original
            for file in ("config", "live"):
                assert (path / file).read_text().strip() == expected
            assert (run / "history").read_text().splitlines()[0] == expected
            profile = (path / "asc").read_text().strip()
            if mode == "manual-asc":
                assert "I1=quic-full-2" in result.stderr and profile.endswith(tail)
                assert profile.split('"')[1] == (path / "share/awgpulse/quic-full-2.txt").read_text().strip()
            else:
                assert profile == asc
            if change_asc:
                assert not any(s.startswith(("wg ", "set ")) for s in actions)
            if mode in ("manual-ip", "manual-ip-fail"):
                assert [s for s in actions if s.startswith("wg ")] == [f"wg {other}"]
                assert "asc" not in actions
            if mode in ("manual-busy", "manual-same", "manual-plain"):
                assert not actions
            if mode == "manual-same":
                assert "No alternative IP" in result.stderr
            if mode == "manual-asc-fail":
                assert "No fresh handshake" in result.stderr
                assert (path / "clock").read_text().strip() == "3"
                assert actions.count("asc") == (4 if timers.get("ASC_PROFILE_TIMEOUT") == 1 else 3)
            if mode.endswith("-fail"):
                assert "Restored pre-search" in result.stderr
            if mode == "manual-busy":
                assert result.returncode == 75
                lock.close()
            print(mode, "PASS", flush=True)
            return
        proc = subprocess.Popen(["sh", "monitor", "./test.conf"], cwd=tmp, env=env)
        idle = mode in ("healthy", "disabled", "wan-down", "transient", "locked")
        success = mode in ("real", "recover", "slow", "slow-up", "no-save", "cache", "alternate", "wg",
                           "tune", "retune", "basic", "fixed", "hosts", "custom-asc", "post-next", "post-tune")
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
            "post-fail": f"No ping reply on nwg3 after applying {other} (timeout {timers.get('POST_APPLY_TIMEOUT', 10)}s)",
            "tune-fail": f"No ping reply on nwg3 after applying {other} (timeout 10s)",
        }
        if mode in reasons:
            assert log.index(f"Applying {other}") < log.index(reasons[mode]) < log.index("Restoring "), log
            assert f"Restored pre-search configuration for {original}" in log
            assert "<b 0x" not in log
        if mode == "tune-fail":
            assert log.index("Trying new ASC parameters") < log.index(f"Applying {other}")
            assert log.count("Trying new ASC parameters") == 2
            assert log.count("Restoring ") == 1
            assert log.index("ASC search timed out") < log.index("Restoring ")
        if mode in ("post-next", "post-tune"):
            assert log.index(f"No ping reply on nwg3 after applying {other}") < log.index("Recovered ")
            assert "Restoring " not in log and "retry in" not in log
            assert actions.count("save") == 1
            assert other not in (run / "history").read_text().splitlines()
        if mode == "post-tune":
            assert log.index("No ping reply") < log.index("No working endpoint") < log.index("Trying new ASC")
            assert [s for s in actions[:actions.index("asc")] if s.startswith("wg ")] == [f"wg {other}"]
        if mode in ("timeout", "retune"):
            profiles = [line.split("I1=")[1].split()[0] for line in log.splitlines() if "I1=" in line]
            assert all(a != b for a, b in zip(profiles, profiles[1:])), log
        if mode == "timeout":
            endpoint = timers.get("ENDPOINT_SEARCH_TIMEOUT", 120)
            asc_time = timers.get("ASC_SEARCH_TIMEOUT", 300)
            interval = timers.get("ASC_PROFILE_TIMEOUT", 30)
            assert len(profiles) == (asc_time + interval - 1) // interval, log
            for phase, limit in (("endpoints", endpoint), ("ASC parameters", asc_time)):
                assert log.count(f"Searching {phase} (up to {limit}s)") == 1, log
                assert log.count(f"Searching {phase}:") == (limit - 1) // 60, log
                if limit > 60:
                    assert f"Searching {phase}: 2 tried, last " in log and f"{limit - 60}s left" in log
            assert f"No working endpoint after {endpoint // 30} attempts" in log
            assert "Trying new ASC parameters: Jc=" in log and " I1=" in log
            assert f"ASC search timed out after {asc_time // 30} endpoint attempts" in log
            assert "<b 0x" not in log
        if mode == "unsupported":
            assert "unsupported or missing ASC" in log
        if mode == "recover":
            assert "Searching endpoints:" not in log and "ASC parameters" not in log
        if mode in ("recover", "slow", "slow-up", "post-fail"):
            assert (path / "probes").read_text().splitlines() == ["1", "2"]
            checks = (path / "confirmations").read_text().splitlines()
            elapsed = int((path / "clock").read_text())
            if mode == "post-fail":
                assert elapsed == timers.get("POST_APPLY_TIMEOUT", 10)
                assert sum(int(s.split()[0]) for s in checks) == elapsed
            else:
                assert elapsed == {"recover": 0, "slow": 8, "slow-up": 3}[mode]
                assert len(checks) == (5 if mode == "slow" else 1)
                assert actions.count(f"set {other}") == 1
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
                assert len(profiles) == 2
                assert actions.count(f"wg {original}") == 2
                assert sum(s.startswith("wg ") for s in actions) == 6
            probes = [s[3:] for s in actions if s.startswith("wg ")]
            if mode == "fixed":
                assert probes == ["203.0.113.11:8443", "203.0.113.12:51820"]
            elif mode == "post-next":
                assert probes == [other, "203.0.113.12:51820"] and final == probes[-1]
                assert profile == asc
            elif mode == "hosts":
                assert probes == [f"203.0.113.{i}:{port}" for port in (500, 443) for i in (11, 12)]
            elif mode == "custom-asc":
                assert probes == ["203.0.113.12:51820"] * 2
                assert f"set {original}" not in actions
                assert profile.split()[3:11] == asc.split()[3:11] and profile.endswith(tail)
            elif mode == "real":
                assert final.endswith(":2408") and final != original
            elif mode == "cache":
                assert probes == ["8.39.204.151:2408"]
                assert (run / "history").read_text().splitlines() == probes
            elif mode == "alternate":
                assert final.endswith(":854")
                assert [s.split(":")[-1] for s in actions if s.startswith("wg ")] == [
                    "2408", "500", "1701", "4500", "854"]
            elif tune:
                assert final == original and profile != asc
                assert profile.endswith(tail if mode != "basic" else ' "" "" "" ""')
                if mode == "tune":
                    packet = (path / "share/awgpulse/quic-full-1.txt").read_text().strip()
                    assert profile.split('"')[1] == packet and "I1=quic-full-1 " in log
                if mode == "basic":
                    assert "I1=sip-invite " in log and "<rd 10>" in profile
            else:
                assert final == other and profile == asc
        else:
            expected = "warp.example:2408" if mode == "hostname" else original
            assert actions and final == expected and profile == asc, (mode, actions)
            assert "save" not in actions
            if mode == "timeout":
                assert (run / "history").read_text() == f"{other}\n8.39.204.151:2408\n"
            else:
                assert not (run / "history").exists()
            if mode == "retry":
                assert (path / "retried").exists()
            if mode == "unsupported":
                assert "asc" not in actions
            if mode.startswith("stop"):
                assert (path / "waiting").exists()
        print(mode, "PASS", flush=True)


for case in ("manual-ip", "manual-asc", "manual-ip-fail", "manual-same", "manual-busy", "manual-plain",
             "fixed", "hosts", "custom-asc", "hostname", "real", "healthy", "disabled", "transient", "wan-down", "locked", "multiple", "recover",
             "no-save", "cache", "wg", "alternate", "stale", "mismatch", "post-fail", "wan-loss",
             "reject", "asc-mismatch", "slow", "slow-up", "post-next",
             "rollback", "retry", "error", "stop", "unsupported", "basic", "tune", "retune", "stop-tune", "timeout"):
    check(case)
check("timeout", ENDPOINT_SEARCH_TIMEOUT=30, ASC_SEARCH_TIMEOUT=30)
check("timeout", ENDPOINT_SEARCH_TIMEOUT=30, ASC_SEARCH_TIMEOUT=90, ASC_PROFILE_TIMEOUT=60)
check("post-fail", POST_APPLY_TIMEOUT=3)
check("post-tune", ENDPOINT_SEARCH_TIMEOUT=10)
check("tune-fail", ASC_SEARCH_TIMEOUT=20)
check("manual-asc-fail", ASC_SEARCH_TIMEOUT=3, POST_APPLY_TIMEOUT=2)
check("manual-asc-fail", ASC_SEARCH_TIMEOUT=3, ASC_PROFILE_TIMEOUT=1)
