"""CLI shortcuts, configuration preflight, and postinstall WAN detection."""
from pathlib import Path
import os
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
src = (root / "files/opt/bin/warpscout-keenetic").read_text()
postsrc = (root / "packaging/postinst").read_text()
template = (root / "files/opt/etc/warpscout/conf.d/warp.conf").read_text()
peer = "bmXOC+F1FxEMF9dyiK2H5/1SUtzH0JuVo51h2wPfgyo="

with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp)
    bin_dir = path / "bin"
    conf_dir = path / "etc/warpscout/conf.d"
    init_dir = path / "etc/init.d"
    for directory in (bin_dir, conf_dir, init_dir):
        directory.mkdir(parents=True)
    env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}")
    env.pop("IPKG_INSTROOT", None)
    env.pop("IPKG_NO_SCRIPT", None)

    def mock(name, body):
        file = bin_dir / name
        file.write_text("#!/bin/sh\n" + body)
        file.chmod(0o755)
        return file

    wrapper = bin_dir / "warpscout-keenetic"
    wrapper.write_text(src.replace("/opt", tmp).replace("/bin/ndmc", str(bin_dir / "ndmc")).replace("/tmp/warpscout-keenetic", str(path / "run")))
    wrapper.chmod(0o755)
    postinst = path / "postinst"
    postinst.write_text(postsrc.replace("/opt", tmp).replace("/bin/ndmc", str(bin_dir / "ndmc")))
    config = conf_dir / "warp.conf"
    config.write_text(template)
    init = init_dir / "S99warpscout-keenetic"
    init.write_text("#!/bin/sh\nprintf '%s\\n' \"$*\"\n")
    init.chmod(0o755)
    mock("vi", 'printf "%s\\n" "$1"')
    for command in ("start", "stop", "restart", "check", "status"):
        result = subprocess.check_output([str(wrapper), command], text=True, env=env)
        assert result.strip() == command, result
    for args, name in (([], "warp.conf"), (["backup"], "backup.conf"), (["backup.conf"], "backup.conf"), ([str(config)], "warp.conf")):
        result = subprocess.check_output([str(wrapper), "config", *args], text=True, env=env)
        assert result.strip() == str(conf_dir / name)
    assert subprocess.run([str(wrapper), "config", "../outside"], env=env).returncode != 0
    print("CLI shortcuts and config editor PASS", flush=True)

    assert "logs" in subprocess.check_output([str(wrapper), "--help"], text=True, env=env)
    first = "I [Jul  2 12:08:39] warpscout-keenetic: [warp/Wireguard0] Monitoring Wireguard0"
    second = "W [Jul 12 12:08:40] warpscout-keenetic[123]: [backup/Wireguard3] Scan failed"
    trying = "N [Dec 23 22:58:33] warpscout-keenetic: [warp/Wireguard3] Trying"
    candidate = "N [Dec 23 22:58:49] warpscout-keenetic: [warp/Wireguard3] Candidate"
    mock("ndmc", f'''[ "$1" = -c ] && [ "$2" = "show log once" ] || exit 1
cat <<'EOF'
Time                Message
{first}
                    (nwg0), check interval 30s
I [Jul 12 12:08:39] ndm: starting warpscout-keenetic: [warp/Wireguard0] Monitoring
                    warpscout-keenetic: ignored continuation
I [Jul 12 12:08:39] warpscout-keenetic-helper: ignored
I [Jul 12 12:08:39] warpscout-keenetic[abc]: ignored
{second}
{trying}
                    192.0.2.10:2408
{candidate}
                    192.0.2.10:2408 did not
                    recover tunnel
EOF
''')
    logs = [str(wrapper), "logs"]
    lines = subprocess.check_output(logs, text=True, env=env).splitlines()
    assert lines == [
        first + " (nwg0), check interval 30s",
        second,
        trying + " 192.0.2.10:2408",
        candidate + " 192.0.2.10:2408 did not recover tunnel",
    ], lines
    mock("ndmc", 'echo "I [Jul 12 12:08:39] ndm: warpscout-keenetic stopped"')
    assert subprocess.check_output(logs, text=True, env=env) == ""
    mock("ndmc", "exit 1")
    result = subprocess.run(logs, text=True, env=env, capture_output=True)
    assert result.returncode != 0 and result.stderr and not result.stdout
    print("System log filtering PASS", flush=True)

    mock("ip", 'case "$*" in "link show dev eth3"|"link show dev eth2.4"|"link show dev ppp0") exit 0;; *) exit 1;; esac')
    mock("warpscout", "exit 0")
    mock("ndmc", f'case "$2" in "show interface Wireguard3") echo "id: Wireguard3"; echo "public-key: {peer}";; *) exit 1;; esac')
    account = path / "etc/warpscout/account.json"
    valid_config = template.replace("WAN=''", "WAN=eth3").replace("Wireguard0", "Wireguard3")

    def validate(conf_text, account_text, expected):
        config.write_text(conf_text)
        if account_text is None:
            account.unlink(missing_ok=True)
        else:
            account.write_text(account_text)
        result = subprocess.run([str(wrapper), "--validate", str(config)], env=env, capture_output=True)
        assert (result.returncode == 0) == expected, result.stderr.decode()
        assert result.stdout == (b"Wireguard3\n" if expected else b"")

    validate(valid_config, '{"account":"test"}', True)
    validate(valid_config, None, False)
    validate(valid_config, "invalid-json", False)
    validate(valid_config.replace("WAN=eth3", "WAN=ppp9"), '{"account":"test"}', True)
    validate(valid_config.replace("WAN=eth3", "WAN="), '{"account":"test"}', False)
    validate(valid_config + '\nWAN_PING_TARGETS=""', '{"account":"test"}', False)
    validate(valid_config + '\nSCAN_ARGS="-p wg"', '{"account":"test"}', True)
    for args in ("-p", "-p awg -gen-i1 random", "-p awg -jc 4", "--proto=awg --jmin=5"):
        validate(valid_config + f'\nSCAN_ARGS="{args}"', '{"account":"test"}', False)
    validate(valid_config.replace(peer, "wrong-key"), '{"account":"test"}', False)
    validate(valid_config.replace("Wireguard3", "Wireguard9"), '{"account":"test"}', False)
    assert not (path / "run").exists()
    print("preflight validation PASS", flush=True)

    def detect(routes, alias, expected, existing="WAN=''"):
        config.write_text(template.replace("WAN=''", existing))
        mock("ip", f'''case "$*" in
"-4 route show default") printf '%s\\n' '{routes}';;
"link show dev eth3"|"link show dev eth2.4"|"link show dev ppp0") exit 0;;
*) exit 1;;
esac''')
        mock("ndmc", f"printf 'system-name: %s\\n' '{alias}'")
        subprocess.run(["sh", str(postinst)], env=env, capture_output=True, check=True)
        assert next(line for line in config.read_text().splitlines() if line.startswith("WAN=")) == expected

    detect("default via 10.43.147.1 dev eth3 metric 1000", "eth3", "WAN=eth3")
    detect("default via 192.0.2.1 dev eth2.4 metric 1000", "eth3", "WAN=eth2.4")
    detect("default dev ppp0", "eth3", "WAN=ppp0")
    detect("", "eth3", "WAN=eth3")
    detect("default via 10.0.0.1 dev nwg0", "eth3", "WAN=''")
    detect("default dev eth3\ndefault dev eth2.4", "eth3", "WAN=''")
    detect("default dev eth3", "eth3", "WAN=eth2.4", existing="WAN=eth2.4")
    detect("", "", "WAN=''")
    print("WAN detection and existing config preserved PASS", flush=True)
