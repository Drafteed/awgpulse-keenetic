"""CLI shortcuts, configuration preflight, and postinstall WAN detection."""
from pathlib import Path
import os
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
src = (root / "files/opt/bin/awgpulse").read_text()
postsrc = (root / "packaging/postinst").read_text()
template = (root / "files/opt/etc/awgpulse/conf.d/warp.conf").read_text()
peer = "bmXOC+F1FxEMF9dyiK2H5/1SUtzH0JuVo51h2wPfgyo="

with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp)
    (path / "share").symlink_to(root / "files/opt/share")
    bin_dir = path / "bin"
    conf_dir = path / "etc/awgpulse/conf.d"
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

    wrapper = bin_dir / "awgpulse"
    wrapper.write_text(src.replace("/opt", tmp).replace("/bin/ndmc", str(bin_dir / "ndmc")).replace("/tmp/awgpulse", str(path / "run")))
    wrapper.chmod(0o755)
    postinst = path / "postinst"
    postinst.write_text(postsrc.replace("/opt", tmp).replace("/bin/ndmc", str(bin_dir / "ndmc")))
    config = conf_dir / "warp.conf"
    config.write_text(template)
    init = init_dir / "S99awgpulse"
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
    first = "I [Jul  2 12:08:39] awgpulse: [warp/Wireguard0] Monitoring Wireguard0"
    second = "W [Jul 12 12:08:40] awgpulse[123]: [backup/Wireguard3] Scan failed"
    trying = "N [Dec 23 22:58:33] awgpulse: [warp/Wireguard3] Trying"
    candidate = "N [Dec 23 22:58:49] awgpulse: [warp/Wireguard3] Candidate"
    mock("ndmc", f'''[ "$1" = -c ] && [ "$2" = "show log once" ] || exit 1
cat <<'EOF'
Time                Message
{first}
                    (nwg0), check interval 30s
I [Jul 12 12:08:39] ndm: starting awgpulse: [warp/Wireguard0] Monitoring
                    awgpulse: ignored continuation
I [Jul 12 12:08:39] awgpulse-helper: ignored
I [Jul 12 12:08:39] awgpulse[abc]: ignored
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
    mock("ndmc", 'echo "I [Jul 12 12:08:39] ndm: awgpulse stopped"')
    assert subprocess.check_output(logs, text=True, env=env) == ""
    mock("ndmc", "exit 1")
    result = subprocess.run(logs, text=True, env=env, capture_output=True)
    assert result.returncode != 0 and result.stderr and not result.stdout
    print("System log filtering PASS", flush=True)

    mock("ip", 'case "$*" in "link show dev eth3"|"link show dev eth2.4"|"link show dev ppp0") exit 0;; *) exit 1;; esac')
    mock("wg", "exit 0")
    mock("ping", "exit 0")
    mock("ndmc", f'case "$2" in "show interface Wireguard3") echo "id: Wireguard3"; echo "public-key: {peer}";; *) exit 1;; esac')
    valid_config = template.replace("WAN_INTERFACE=''", "WAN_INTERFACE=eth3").replace("Wireguard0", "Wireguard3")

    def validate(conf_text, expected):
        config.write_text(conf_text)
        result = subprocess.run([str(wrapper), "--validate", str(config)], env=env, capture_output=True)
        assert (result.returncode == 0) == expected, result.stderr.decode()
        assert result.stdout == (b"Wireguard3\n" if expected else b"")

    validate(valid_config, True)
    validate(valid_config.replace("WAN_INTERFACE=eth3", "WAN_INTERFACE=ppp9"), True)
    validate(valid_config.replace("WAN_INTERFACE=eth3", "WAN_INTERFACE="), False)
    validate(valid_config.replace(peer, "wrong-key"), False)
    validate(valid_config.replace("Wireguard3", "Wireguard9"), False)
    validate(valid_config + '\nENDPOINTS="192.0.2.1:443"\nPORTS=""\nFALLBACK_PORTS=""', True)
    for endpoints in ("", " ", "192.0.2", "192.0.2.256", "192.0.2.01", "192.0.2.1/24",
                      "192.0.2.0/33", "192.0.2.0/24:500", "192.0.2.1:0", "192.0.2.1:65536"):
        validate(valid_config + f'\nENDPOINTS="{endpoints}"', False)
    validate(valid_config + '\nPORTS=""', False)
    validate(valid_config + '\nFALLBACK_PORTS="443 invalid"', False)
    for option in ('WAN_PING_TARGETS=""', "IPS_PER_SUBNET=0", "IPS_PER_SUBNET=257", "AUTO_TUNE_ASC=x",
                   "ENDPOINT_SEARCH_TIMEOUT=0", "ASC_SEARCH_TIMEOUT=-1", "ASC_PROFILE_TIMEOUT=0",
                   "SAVE_ROUTER_CONFIG=1", "ENDPOINT_PROBE_TIMEOUT=0", "POST_APPLY_TIMEOUT=-1", "ENDPOINT_CACHE_SIZE=no"):
        validate(valid_config + "\n" + option, False)
    assert not (path / "run").exists()
    print("preflight validation PASS", flush=True)

    def detect(routes, alias, expected, existing="WAN_INTERFACE=''"):
        config.write_text(template.replace("WAN_INTERFACE=''", existing))
        mock("ip", f'''case "$*" in
"-4 route show default") printf '%s\\n' '{routes}';;
"link show dev eth3"|"link show dev eth2.4"|"link show dev ppp0") exit 0;;
*) exit 1;;
esac''')
        mock("ndmc", f"printf 'system-name: %s\\n' '{alias}'")
        subprocess.run(["sh", str(postinst)], env=env, capture_output=True, check=True)
        assert next(line for line in config.read_text().splitlines() if line.startswith("WAN_INTERFACE=")) == expected

    detect("default via 10.43.147.1 dev eth3 metric 1000", "eth3", "WAN_INTERFACE=eth3")
    detect("default via 192.0.2.1 dev eth2.4 metric 1000", "eth3", "WAN_INTERFACE=eth2.4")
    detect("default dev ppp0", "eth3", "WAN_INTERFACE=ppp0")
    detect("", "eth3", "WAN_INTERFACE=eth3")
    detect("default via 10.0.0.1 dev nwg0", "eth3", "WAN_INTERFACE=''")
    detect("default dev eth3\ndefault dev eth2.4", "eth3", "WAN_INTERFACE=''")
    detect("default dev eth3", "eth3", "WAN_INTERFACE=eth2.4", existing="WAN_INTERFACE=eth2.4")
    detect("", "", "WAN_INTERFACE=''")
    print("WAN detection and existing config preserved PASS", flush=True)
