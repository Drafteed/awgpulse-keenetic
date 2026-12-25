# Keenetic AWG Pulse

Keenetic AWG Pulse monitors WireGuard and AmneziaWG tunnels on KeeneticOS and restores connectivity by switching endpoints or adjusting AmneziaWG settings.

## Installation

Requires Entware and a dedicated tunnel with one peer and a configured endpoint. OPKG installs the dependencies automatically. If needed, [enable HTTPS support in OPKG](https://github.com/Entware/Entware/wiki/Using-HTTPS-with-opkg).

```sh
mkdir -p /opt/etc/opkg
echo "src/gz awgpulse https://drafteed.github.io/awgpulse-keenetic" > /opt/etc/opkg/awgpulse.conf
opkg update
opkg install awgpulse
```

The installer detects the WAN and WARP interfaces and **starts the service automatically** when it finds a unique WARP tunnel and the WAN interface is set. Check the result with `awgpulse status`.

The tunnel must have a single peer with the WARP public key and a configured endpoint. The installer preserves existing interface settings. On a fresh install it skips automatic startup if `TUNNEL_INTERFACE` was already set.

### Manual setup

If `TUNNEL_INTERFACE` is empty, list the WireGuard interfaces and their descriptions in Entware.

```sh
LD_LIBRARY_PATH= ndmc -c "show running-config" | awk '$1 == "interface" { wg = ($2 ~ /^Wireguard[0-9]+$/) } wg && ($1 == "interface" || $1 == "description")'
```

For example, if your tunnel is listed under `interface Wireguard3`, set `TUNNEL_INTERFACE=Wireguard3`. Check `WAN_INTERFACE` and `PEER_PUBLIC_KEY`. The bundled configuration targets Cloudflare WARP. For another peer, [replace the endpoints and ports](#endpoints) before starting.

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
| `TUNNEL_INTERFACE` | Auto-detected or empty | Keenetic interface matched by `PEER_PUBLIC_KEY` |
| `PEER_PUBLIC_KEY` | WARP public key | Only peer on the tunnel |
| `ENDPOINTS` | 14 WARP subnets | IPv4 addresses, CIDR subnets or fixed `IP:port` pairs |
| `PORTS` | `2408 500 1701 4500` | Primary UDP ports for entries without a port |
| `FALLBACK_PORTS` | 50 additional ports | Optional UDP ports to try after the primary ports |
| `IPS_PER_SUBNET` | 5 | Random IPv4 addresses per subnet in the initial search (1–256) |
| `HEALTH_CHECK_INTERVAL` | 30 | Seconds between health checks |
| `FAILURES_BEFORE_RECOVERY` | 3 | Consecutive failures after the initial grace check |
| `TUNNEL_PING_TARGETS` | `1.1.1.1 9.9.9.9` | Tunnel targets. One reply is enough |
| `WAN_PING_TARGETS` | `9.9.9.9 1.1.1.1` | WAN targets. One reply is enough |
| `ENDPOINT_SEARCH_TIMEOUT` | 120 | Seconds to search for endpoints with the current settings, including cached endpoints |
| `ENDPOINT_CACHE_SIZE` | 10 | Successful endpoints to remember per interface until reboot |
| `ENDPOINT_PROBE_TIMEOUT` | 1 | Seconds to wait for the first ping on each candidate |
| `AUTO_TUNE_ASC` | yes | Try new AmneziaWG parameters if endpoint recovery fails |
| `ASC_SEARCH_TIMEOUT` | 300 | Total seconds for all new ASC profiles and their endpoint trials |
| `ASC_PROFILE_TIMEOUT` | 30 | Seconds to probe endpoints after applying each new ASC profile |
| `POST_APPLY_TIMEOUT` | 10 | Seconds to wait for the tunnel to come up after applying settings |
| `SAVE_ROUTER_CONFIG` | yes | Save the router's entire running configuration after recovery |

### Endpoints

All endpoints must serve the same peer. This example uses a different port on each address.

```sh
ENDPOINTS="203.0.113.10:443 203.0.113.20:51820"
PORTS=""
FALLBACK_PORTS=""
```

You can mix addresses, subnets and fixed pairs. Here the monitor tries port 443 on the first address and a random sample from the subnet, then falls back to 51820. An explicit port takes precedence even if the address also belongs to a listed subnet.

```sh
ENDPOINTS="203.0.113.10 192.0.2.0/24 203.0.113.20:8443"
PORTS="443"
FALLBACK_PORTS="51820"
```

Set `TUNNEL_PING_TARGETS` to addresses reachable through this tunnel. For plain WireGuard, set `AUTO_TUNE_ASC=no`.

### Recovery

Recovery starts after consecutive failed checks while the WAN is online. The monitor tries recently successful endpoints first, then searches for new ones. Each attempt briefly interrupts the tunnel.

If the search fails and `AUTO_TUNE_ASC=yes`, the monitor varies only `Jc`, `Jmin`, `Jmax` and `I1` on compatible AmneziaWG tunnels. It randomly selects an I1 profile from `dns`, `dns-2`, `stun`, `sip-options`, `sip-invite`, `quic`, `quic-full-1` and `quic-full-2`, skipping the previous profile.

If an endpoint stops responding after Keenetic applies it, the monitor continues the search with the time remaining. Only a verified endpoint is cached and saved. **By default, recovery saves the router's entire running configuration.** Set `SAVE_ROUTER_CONFIG=no` to save changes manually.

If recovery fails or is interrupted, the monitor restores the previous settings. After a failure it retries in 1, 2, 4, 8 and then 15 minutes.

### Multiple tunnels

Use one `.conf` file per tunnel in `/opt/etc/awgpulse/conf.d/`. Each file must specify a different `TUNNEL_INTERFACE` and one peer.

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
| Find a different endpoint IP and keep ASC | `awgpulse force-ip [file]` |
| Try new ASC settings on the current endpoint | `awgpulse force-asc [file]` |
| Restart | `awgpulse restart` |
| Stop | `awgpulse stop` |

Both commands default to `warp.conf`. For another tunnel, use its config name, e.g. `awgpulse force-asc backup` for `backup.conf`. `force-ip` skips the current IP on all ports. `force-asc` requires a supported ASC configuration and works even with `AUTO_TUNE_ASC=no`.

You can leave the monitor running. Both commands show progress in the terminal, briefly interrupt the tunnel and respect `SAVE_ROUTER_CONFIG`. If the search fails or you press Ctrl+C, awgpulse restores the previous settings.

### Update

```sh
opkg update
opkg upgrade awgpulse
awgpulse status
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
