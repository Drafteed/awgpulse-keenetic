# WARPSCOUT Keenetic

WARPSCOUT Keenetic monitors existing Cloudflare WARP tunnels on KeeneticOS. If a tunnel stops responding while the WAN is online, the service tries alternative endpoints. If none work, it also tries new AmneziaWG parameters on compatible tunnels. It saves the first working combination and restores the original settings if recovery fails.

## Installation

You need Entware and a configured WireGuard or AmneziaWG tunnel for WARP. Supported Entware architectures are `mipsel-3.4`, `mips-3.4` and `aarch64-3.10`.

1. If OPKG needs [HTTPS support](https://github.com/Entware/Entware/wiki/Using-HTTPS-with-opkg), install it first.

   ```sh
   opkg update
   opkg install wget-ssl ca-certificates
   ```

2. Add the repository and install the package. It includes [WARPSCOUT](https://github.com/vernette/warpscout) and replaces any existing `/opt/bin/warpscout`.

   ```sh
   mkdir -p /opt/etc/opkg
   echo "src/gz warpscout-keenetic https://drafteed.github.io/warpscout-keenetic" > /opt/etc/opkg/warpscout-keenetic.conf
   opkg update
   opkg install warpscout-keenetic
   ```

3. Register the scanner account once for all tunnels. Your tunnel keys stay unchanged.

   ```sh
   warpscout-keenetic register
   ```

4. Check your tunnel details and edit the configuration in `vi`. Replace `Wireguard0` with your Keenetic interface name.

   ```sh
   ndmc -c "show interface Wireguard0"
   warpscout-keenetic config
   ```

   Verify the detected `WAN` or fill it in if empty. Set `TUNNEL` to the Keenetic interface name and check that `PEER` matches the peer public key.

5. Start the service and check its status. Entware starts it automatically on subsequent boots.

   ```sh
   warpscout-keenetic start
   warpscout-keenetic status
   ```

## Configuration

The default configuration is [`warp.conf`](files/opt/etc/warpscout/conf.d/warp.conf). Run `warpscout-keenetic restart` after editing it.

| Setting | Default | Description |
| --- | --- | --- |
| `WAN` | Auto-detected or empty | Linux WAN interface used for scans |
| `TUNNEL` | `Wireguard0` | Keenetic tunnel interface |
| `PEER` | Standard WARP key | Peer public key |
| `CHECK_INTERVAL` | `30` | Seconds between health checks |
| `FAIL_THRESHOLD` | `3` | Consecutive failed checks before recovery |
| `RECOVERY_DELAY` | `10` | Seconds to wait after restarting the tunnel |
| `PING_TARGETS` | `1.1.1.1 9.9.9.9` | Tunnel ping targets. One reply is enough |
| `WAN_PING_TARGETS` | `9.9.9.9 1.1.1.1` | WAN ping targets. One reply is enough |
| `SCAN_INTERVAL` | `43200` | Seconds between scans (12 hours). Use `0` to disable periodic scans only |
| `CACHE_SIZE` | `10` | Maximum endpoints cached per tunnel |
| `SAVE_CONFIG` | `yes` | Save the router's running configuration after recovery |
| `SCAN_ARGS` | `-p awg -n 1 -jt 2` | Space-separated WARPSCOUT scan options. Use `-p wg` for plain WireGuard |

Set `SAVE_CONFIG=no` to skip automatic saves. The new endpoint and any changed AmneziaWG parameters still become permanent if you save the router's configuration later.

The monitor starts even if the configured WAN interface is still missing at boot. While no WAN target responds, it skips scans and recovery and resets the tunnel failure count. Choose targets that answer pings over your WAN.

Scans time out after 5 minutes. After a failed scan or recovery, the monitor retries scanning after 1, 2, 4, 8 and then 15 minutes, on the next check. If restoring the original endpoint fails, it tries once more after 1 second.

### Automatic AmneziaWG recovery

With the default `-p awg`, the monitor automatically reads `Jc`, `Jmin`, `Jmax` and `I1` from compatible WARP tunnels on KeeneticOS 5.1 or later. Remove manual junk and I1 flags from `SCAN_ARGS` before upgrading. The monitor rejects configurations that specify them.

The monitor tries the cached endpoints first. If none work or the scan returns no usable endpoints, it runs `find-junk` with a random I1 profile while the tunnel is down and WAN is online. A 1% search threshold lets it try the first promising set. A separate scan with those exact parameters checks for zero packet loss. Each command has a 5-minute timeout.

Only then does the monitor try the new settings on the router, including the original endpoint if it passed the scan. It verifies connectivity twice and checks the endpoint and ASC settings before saving. `SAVE_CONFIG=no` keeps changes in the running configuration only. On failure or service stop during a trial, it restores the original endpoint and full ASC line.

ASC applies to the whole interface. Tuning requires one peer, existing ASC settings, standard WARP headers (`1 2 3 4`), zero S values and no header protection key. The monitor preserves I2–I5 and the optional KeeneticOS 5.2 timing and padding settings. Unsupported layouts retain endpoint-only recovery.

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

`stop` waits up to 15 seconds for all monitors to exit. If one is still running, the command returns an error and `restart` skips startup.

### Update

An upgrade stops the service and keeps your account and settings.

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

Run `./build.sh` on Linux with curl, GNU tar, gzip and coreutils installed. The script writes the packages, OPKG index and checksums to `dist/`.

Release builds use the Git tag without the leading `v` (for example, `v1.2.3` or `v1.2.3-rc.1`). Local and manual builds default to `0.0.0-dev`. To override it, run `VERSION=1.2.3 ./build.sh` or set the `version` input in GitHub Actions.

## License

WARPSCOUT Keenetic is licensed under the [MIT License](LICENSE).
The bundled [WARPSCOUT](https://github.com/vernette/warpscout) by vernette has its own [MIT License](packaging/WARPSCOUT-LICENSE).
