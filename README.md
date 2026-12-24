# WARPSCOUT Keenetic

An Entware watchdog for existing Cloudflare WARP tunnels on KeeneticOS. It uses `wg` and `ip` to test endpoints on the router's own WireGuard or AmneziaWG interface. It only switches addresses when the tunnel fails and the WAN is online. No scanner account is required.

## Installation

Use a dedicated WARP interface with one peer and an endpoint. Entware needs `wireguard-tools` and `flock`, both installed by OPKG. The package is architecture independent. For [HTTPS support in OPKG](https://github.com/Entware/Entware/wiki/Using-HTTPS-with-opkg), install `wget-ssl` and `ca-certificates` if needed.

```sh
mkdir -p /opt/etc/opkg
echo "src/gz warpscout-keenetic https://drafteed.github.io/warpscout-keenetic" > /opt/etc/opkg/warpscout-keenetic.conf
opkg update
opkg install warpscout-keenetic
```

Check the interface name, WARP peer and detected WAN. For example, Keenetic's `Wireguard0` corresponds to Linux `nwg0`.

```sh
ndmc -c "show interface Wireguard0"
wg show nwg0 endpoints
warpscout-keenetic config
warpscout-keenetic start
warpscout-keenetic status
```

## Configuration

Each tunnel has a separate [configuration file](files/opt/etc/warpscout/conf.d/warp.conf). Restart the service after editing.

| Setting | Default | Description |
| --- | --- | --- |
| `WAN` | Auto-detected or empty | Linux interface for WAN health checks |
| `TUNNEL` | `Wireguard0` | Keenetic interface |
| `PEER` | WARP public key | Only peer on the tunnel |
| `CHECK_INTERVAL` | 30 | Seconds between health checks |
| `FAIL_THRESHOLD` | 3 | Consecutive failures after the initial grace check |
| `PING_TARGETS` | `1.1.1.1 9.9.9.9` | Tunnel targets. One reply is enough |
| `WAN_PING_TARGETS` | `9.9.9.9 1.1.1.1` | WAN targets. One reply is enough |
| `PROBE_TIMEOUT` | 1 | Seconds to wait for the first probe |
| `CONFIRM_DELAY` | 1 | Seconds between confirmation checks |
| `RECOVERY_DELAY` | 4 | Seconds to wait after applying settings via Keenetic |
| `SAMPLES` | 5 | Random IPv4 addresses per WARP subnet (1–256) |
| `CACHE_SIZE` | 10 | Successful endpoints to remember per interface until reboot |
| `TUNE_ASC` | yes | Try new AmneziaWG parameters if endpoint recovery fails |
| `SAVE_CONFIG` | yes | Save the router's entire running configuration after recovery |

### Recovery

The monitor waits for the WAN at boot and resets the failure counter while the WAN is down. It serializes recovery across tunnels. Each trial briefly takes the Linux interface down, changes the peer endpoint with `wg set` and brings it up. A fresh handshake, the expected live address and successful tunnel pings are required.

Recent successes come first. The monitor samples the 14 IPv4 pools from [WARPSCOUT 0.19.0](https://github.com/vernette/warpscout/tree/v0.19.0), including addresses ending in .0 and .255. It checks the four primary ports on up to 12 addresses and falls back to 50 alternate ports. The first confirmed combination wins. Trials run sequentially on one interface, so a five-minute search may end before all combinations are tested.

If that fails, compatible single-peer WARP tunnels get a further five minutes for ASC trials. Each attempt picks `Jc` from 4–6, `Jmin` from 10–50 and `Jmax` from `Jmin + 20` to `Jmin + 100`. The monitor tries the original endpoint, history and one random address per subnet. It uses the first confirmed success, matching the previous service's 1% search threshold on 14 addresses.

I1 profiles are chosen randomly from DNS, SIP, STUN and QUIC. The first three are generated locally. [QUIC templates](files/opt/share/warpscout-keenetic/quic.txt) were generated with WARPSCOUT's `genQUICI1` for its four default hosts, four per host. AmneziaWG fills the random fields at send time. QUIC headers come from this fixed set. Existing I2–I5 and KeeneticOS 5.2 timing and padding fields are preserved. Plain WireGuard and unsupported ASC layouts use endpoint recovery only.

Direct `wg` changes do not update Keenetic's running configuration. The monitor applies the winner via `ndmc`, checks connectivity again and verifies the configured and live endpoints before saving. With `SAVE_CONFIG=no` changes stay in the running configuration until saved manually or rebooted. Failed or interrupted trials restore the original settings. Recovery retries after 1, 2, 4, 8 and then 15 minutes.

### Multiple tunnels

Use one `.conf` file per tunnel in `/opt/etc/warpscout/conf.d/`. Each file must specify a different `TUNNEL` and one WARP peer.

```sh
cd /opt/etc/warpscout/conf.d/
cp -i warp.conf backup.conf
warpscout-keenetic config backup
warpscout-keenetic restart
```

To stop monitoring a tunnel, rename its file to end in `.disabled` and restart the service.

## Management

| Task | Command |
| --- | --- |
| Start | `warpscout-keenetic start` |
| Check each monitor | `warpscout-keenetic status` or `warpscout-keenetic check` |
| View logs | `warpscout-keenetic logs` |
| Restart | `warpscout-keenetic restart` |
| Stop | `warpscout-keenetic stop` |

`warpscout-keenetic logs` shows entries from all monitors still available in the Keenetic system log. To see the latest 50 entries, run `warpscout-keenetic logs | tail -n 50`.

During a search, the monitor reports the stage, attempt count, last endpoint and remaining time once a minute. ASC trials log the I1 profile name and junk parameters. If a candidate fails after `Applying`, the log identifies the failed check. A successful rollback restores the configuration from the start of that search, even if the tunnel was already offline.

`stop` waits up to 15 seconds for all monitors to exit. If one is still running, the command returns an error and `restart` skips startup.

### Update

An upgrade stops the service. When moving from a scanner-based release, replace the old scan settings with the current configuration above.

```sh
opkg update
opkg upgrade warpscout-keenetic
warpscout-keenetic start
```

### Uninstall

```sh
opkg remove warpscout-keenetic
rm -f /opt/etc/opkg/warpscout-keenetic.conf
```

## Building

Run `./build.sh` on Linux with GNU tar, gzip and coreutils installed. The script writes the packages, OPKG index and checksums to `dist/`.

Release builds use the Git tag without the leading `v` (for example, `v1.2.3` or `v1.2.3-rc.1`). Local and manual builds default to `0.0.0-dev`. To override it, run `VERSION=1.2.3 ./build.sh` or set the `version` input in GitHub Actions.

## License

WARPSCOUT Keenetic is licensed under the [MIT License](LICENSE).
The address pools, port lists and ASC generators are adapted from [WARPSCOUT](https://github.com/vernette/warpscout) under its [MIT License](packaging/WARPSCOUT-LICENSE).
