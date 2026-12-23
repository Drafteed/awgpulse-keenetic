"""WARP ASC recovery using the KeeneticOS 5.1/5.2 CLI and WARPSCOUT 0.19 output."""
from pathlib import Path
import os
import subprocess
import tempfile
import time

root = Path(__file__).resolve().parents[1]
src = (root / "files/opt/bin/warpscout-keenetic").read_text()
original = "188.114.97.14:2408"
other = "8.6.112.3:2408"
old_i1 = "<b 0x" + "ce" * 1500 + ">"
new_i1 = "<r 2><b 0xc0ffee><rc 10><rd 4>"
base = "4 40 70 0 0 1 2 3 4"
custom = "8 50 1000 68 149 1146457265 249755488 1209847463 1626647882"
tail = ' "" "" "" ""'
extended = ' "<r 32>" "<rd 8>" "<rc 12>" "<t><r 8>" "" 0 32 110 130 4 6 170 190 8 12 18 22 0 0'

for mode in ("success", "extended", "basic", "no-save", "rollback", "stop", "rejected",
             "invalid", "changed", "recovered", "empty", "no-match", "multiple", "timeout",
             "endpoint-only", "custom", "retry", "changed-endpoint", "scan-error", "wg"):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)
        suffix = extended if mode == "extended" else tail
        old = base if mode == "basic" else f'{base} 0 0 "{old_i1}"{suffix}'
        if mode == "custom": old = custom
        target = original if mode in ("success", "basic") else other
        new = f'6 20 80 0 0 1 2 3 4 0 0 "{new_i1}"{suffix}'
        (path / "asc").write_text(old + "\n")
        (path / "endpoint").write_text(original + "\n")
        (path / "bin").mkdir()
        (path / "etc/warpscout").mkdir(parents=True)
        (path / "etc/warpscout/account.json").write_text("{}")
        (path / "warp.conf").write_text("WAN=eth3\nTUNNEL=Wireguard3\nPEER=warp=\n"
            "CHECK_INTERVAL=1\nFAIL_THRESHOLD=2\nRECOVERY_DELAY=2\n"
            + ('SCAN_ARGS="-p wg"\n' if mode == "wg" else "")
            + ('SCAN_ARGS="--proto=awg"\n' if mode == "extended" else "")
            + ("SAVE_CONFIG=no\n" if mode == "no-save" else ""))
        (path / "daemon").write_text(src.replace("/opt", tmp).replace("/tmp/warpscout-keenetic", tmp + "/run")
                                     .replace("/bin/ndmc", tmp + "/bin/ndmc"))

        def mock(name, code):
            file = path / "bin" / name
            file.write_text("#!/bin/sh\n" + code)
            file.chmod(0o755)

        mock("ndmc", r'''
ep=$(cat endpoint)
case "$2" in
    "show interface Wireguard3")
        printf 'state: up\nenabled: yes\npublic-key: warp=\nremote-endpoint-address: %s\nremote-port: 2408\n' "${ep%:*}";;
    "show running-config")
        echo "interface Wireguard1"; echo "  wireguard asc $CUSTOM"
        echo "interface Wireguard3"; echo "  wireguard asc $(cat asc)"
        echo "  wireguard peer warp="; echo "    endpoint $ep"
        if [ "$MODE" = multiple ]; then echo "  wireguard peer second="; fi;;
    "interface Wireguard3 wireguard asc "*)
        echo asc >> actions
        if [ "$MODE" = rejected ] && [ ! -f rejected ]; then touch rejected; exit 0; fi
        if [ "$MODE" = retry ] && [ "$(cat asc)" = "$NEW" ] && [ ! -f retried ]; then touch retried; exit 1; fi
        printf '%s\n' "${2#* asc }" > asc;;
    "interface Wireguard3 wireguard peer warp= endpoint "*)
        echo "${2##* }" > endpoint; echo "${2##* }" >> actions;;
    "interface Wireguard3 down"|"interface Wireguard3 up") ;;
    "system configuration save") echo save >> actions;;
    *) echo unexpected >> actions; exit 1;;
esac
''')
        mock("ping", '''
[ "$2" = eth3 ] && exit 0
[ "$MODE" = endpoint-only ] && [ "$(cat endpoint)" = "$OTHER" ] && exit 0
[ "$MODE" = recovered ] && [ -f searched ] && exit 0
[ "$MODE" != rollback ] && [ "$MODE" != retry ] && [ "$(cat asc)" = "$NEW" ] && [ "$(cat endpoint)" = "$TARGET" ]
''')
        mock("warpscout", r'''
case "$*" in *" -a $PWD/etc/warpscout/account.json -I eth3") ;; *) exit 1;; esac
if [ "$1" = find-junk ]; then
    case "$*" in *" -gen-i1 random "*) ;; *) exit 1;; esac
    echo search >> actions; touch searched
    case "$MODE" in
        timeout) exec /bin/sleep 30;;
        invalid) echo './warpscout scan -proto awg -jc 4 -jmin 10 -jmax 50 -i1 "<r 2>$(touch unsafe)"'; exit;;
        changed) echo "5 10 60 0 0 1 2 3 4" > asc;;
        changed-endpoint) echo "$OTHER" > endpoint;;
    esac
    echo "./warpscout scan -proto awg -jc 6 -jmin 20 -jmax 80 -i1 \"$I1\""
    exit
fi
while [ "$#" -gt 0 ]; do
    case "$1" in -jc) jc=$2;; -jmin) lo=$2;; -jmax) hi=$2;; -i1) i1=$2;; esac
    shift
done
if [ -f searched ]; then
    [ "$jc $lo $hi $i1" = "6 20 80 $I1" ] || exit 1
    ep=$TARGET
    if [ "$MODE" = no-match ]; then echo '{"working":[]}'; exit 1; fi
else
    case "$MODE" in
        multiple|custom|wg) [ -z "$jc$lo$hi$i1" ] || exit 1;;
        *) [ "$jc $lo $hi $i1" = "4 40 70 $OLD_I1" ] || exit 1;;
    esac
    ep=$OTHER
    if [ "$MODE" = empty ]; then echo '{"working":[]}'; exit 1; fi
    if [ "$MODE" = scan-error ]; then echo '{'; exit 1; fi
fi
printf '{"working":[{"endpoint":"%s","measured":true,"torn":false,"loss_pct":0}]}\n' "$ep"
''')
        mock("logger", 'echo "$*" >> log')
        mock("sleep", '''
case "$MODE:$1" in
    timeout:300) exec /bin/sleep 0.15;;
    *:300) exec /bin/sleep 30;;
    stop:2) if [ -f searched ]; then touch stopping; exec /bin/sleep 30; fi;;
esac
exec /bin/sleep 0.04
''')
        env = dict(os.environ, MODE=mode, OLD_I1="none" if mode == "basic" else old_i1, I1=new_i1,
                   NEW=new, TARGET=target, OTHER=other, CUSTOM=custom)
        proc = subprocess.Popen(["sh", "daemon", str(path / "warp.conf")], cwd=path, env=env)
        try:
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                log = (path / "log").read_text() if (path / "log").exists() else ""
                if (path / "stopping").exists() or "Recovered" in log or "Scan failed" in log or "Recovery failed" in log:
                    break
                if mode == "no-match" and "No usable" in log: break
                if mode in ("multiple", "custom") and "Cannot tune" in log: break
                if mode == "recovered" and log.count("Cached") >= 2: break
                time.sleep(0.03)
            else:
                raise AssertionError((mode, log))
        finally:
            proc.terminate()
            proc.wait(timeout=3)
        if mode == "scan-error":
            assert not (path / "actions").exists() and "Scan failed" in log
            print("AWG", mode, "PASS", flush=True)
            continue
        actions = (path / "actions").read_text().splitlines()
        ok = mode in ("success", "basic", "extended", "no-save", "empty")
        expected = [] if mode == "empty" else [other, original]
        if mode not in ("multiple", "custom", "wg"): expected.append("search")
        if mode == "endpoint-only": expected = [other, "save"]
        if ok:
            expected += ["asc", target]
            if mode != "no-save": expected.append("save")
        if mode in ("rollback", "stop", "retry"): expected += ["asc", target, "asc", original]
        if mode == "retry": expected += ["asc", original]
        if mode == "rejected": expected += ["asc", "asc", original]
        assert actions == expected, (mode, actions, log)
        assert (path / "endpoint").read_text().strip() == (target if ok or mode in ("endpoint-only", "changed-endpoint") else original)
        actual = (path / "asc").read_text().strip()
        assert actual == (new if ok else "5 10 60 0 0 1 2 3 4" if mode == "changed" else old), mode
        assert (path / "run/Wireguard3/endpoints").read_text().strip() == (target if ok else other)
        assert not (path / "unsafe").exists() and old_i1 not in log and new_i1 not in log
        print("AWG", mode, "PASS", flush=True)
