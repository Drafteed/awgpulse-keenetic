# Keenetic AWG Pulse

Keenetic AWG Pulse monitors Cloudflare WARP tunnels on KeeneticOS and automatically restores connectivity by switching endpoints or adjusting AmneziaWG settings.

## Installation

Requires Entware and a dedicated WARP tunnel with one peer and a configured endpoint. OPKG installs the dependencies automatically. If needed, [enable HTTPS support in OPKG](https://github.com/Entware/Entware/wiki/Using-HTTPS-with-opkg).

```sh
mkdir -p /opt/etc/opkg
echo "src/gz awgpulse https://drafteed.github.io/awgpulse-keenetic" > /opt/etc/opkg/awgpulse.conf
opkg update
opkg install awgpulse
```

To find `TUNNEL_INTERFACE`, list the WireGuard interfaces and their descriptions in Entware.

```sh
ndmc -c "show running-config" | awk '$1 == "interface" { wg = ($2 ~ /^Wireguard[0-9]+$/) } wg && ($1 == "interface" || $1 == "description")'
```

For example, if your WARP tunnel is listed under `interface Wireguard3`, set `TUNNEL_INTERFACE=Wireguard3`. Check `WAN_INTERFACE` and `PEER_PUBLIC_KEY` before starting the service.

```sh
awgpulse config
awgpulse start
awgpulse status
```

## Configuration

Each tunnel has a separate [configuration file](files/opt/etc/awgpulse/conf.d/warp.conf). Restart the service after editing.

| Setting | Default | Description |
| --- | --- | --- |
| `WAN_INTERFACE` | Auto-detected or empty | Linux interface for WAN health checks |
| `TUNNEL_INTERFACE` | `Wireguard0` | Keenetic interface |
| `PEER_PUBLIC_KEY` | WARP public key | Only peer on the tunnel |
| `HEALTH_CHECK_INTERVAL` | 30 | Seconds between health checks |
| `FAILURES_BEFORE_RECOVERY` | 3 | Consecutive failures after the initial grace check |
| `TUNNEL_PING_TARGETS` | `1.1.1.1 9.9.9.9` | Tunnel targets. One reply is enough |
| `WAN_PING_TARGETS` | `9.9.9.9 1.1.1.1` | WAN targets. One reply is enough |
| `ENDPOINT_SEARCH_TIMEOUT` | 120 | Seconds to search for endpoints with the current settings, including cached endpoints |
| `IPS_PER_SUBNET` | 5 | Random IPv4 addresses per WARP subnet in the initial search (1–256) |
| `ENDPOINT_CACHE_SIZE` | 10 | Successful endpoints to remember per interface until reboot |
| `ENDPOINT_PROBE_TIMEOUT` | 1 | Seconds to wait for the first ping on each candidate |
| `AUTO_TUNE_ASC` | yes | Try new AmneziaWG parameters if endpoint recovery fails |
| `ASC_SEARCH_TIMEOUT` | 300 | Total seconds for all new ASC profiles and their endpoint trials |
| `ASC_PROFILE_TIMEOUT` | 30 | Seconds to probe endpoints after applying each new ASC profile |
| `POST_APPLY_TIMEOUT` | 10 | Seconds to wait for the tunnel to come up after applying settings |
| `SAVE_ROUTER_CONFIG` | yes | Save the router's entire running configuration after recovery |

### Recovery

Recovery starts after consecutive failed checks while the WAN is online. The monitor tries recently successful endpoints first, then searches for new ones. Each attempt briefly interrupts the tunnel.

If the search fails and `AUTO_TUNE_ASC=yes`, the monitor tries new ASC settings on compatible AmneziaWG tunnels. It randomly selects an I1 profile from `dns`, `dns-icloud`, `stun`, `sip-options`, `sip-invite`, `quic`, skipping the previous profile.

The monitor verifies connectivity before saving changes. **By default, recovery saves the router's entire running configuration.** Set `SAVE_ROUTER_CONFIG=no` to save changes manually.

If recovery fails or is interrupted, the monitor restores the previous settings. After a failure it retries in 1, 2, 4, 8 and then 15 minutes.

### Multiple tunnels

Use one `.conf` file per tunnel in `/opt/etc/awgpulse/conf.d/`. Each file must specify a different `TUNNEL_INTERFACE` and one WARP peer.

```sh
cd /opt/etc/awgpulse/conf.d/
cp -i warp.conf backup.conf
awgpulse config backup
awgpulse restart
```

To stop monitoring a tunnel, rename its file to end in `.disabled` and restart the service.

## Management

| Task | Command |
| --- | --- |
| Start | `awgpulse start` |
| Check each monitor | `awgpulse status` or `awgpulse check` |
| View logs | `awgpulse logs` |
| Restart | `awgpulse restart` |
| Stop | `awgpulse stop` |

The log shows recovery progress, ASC profiles and reasons for rollback.

### Update

An upgrade stops the service. Start it again after updating.

```sh
opkg update
opkg upgrade awgpulse
awgpulse start
```

### Uninstall

```sh
opkg remove awgpulse
rm -f /opt/etc/opkg/awgpulse.conf
```

## Building

Run `./build.sh` on Linux with GNU tar, gzip and coreutils installed. The package, OPKG index and checksums appear in `dist/`. To set a version, run `VERSION=1.2.3 ./build.sh`.

## Special thanks

Inspired by [WARPSCOUT](https://github.com/vernette/warpscout) project.

## License

[The MIT License (MIT)](LICENSE)
