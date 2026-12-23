# WARPSCOUT Keenetic

An endpoint watchdog for existing Cloudflare WARP WireGuard/AmneziaWG tunnels on KeeneticOS with Entware. It switches endpoints only when the tunnel stops responding, checks the replacement in the actual tunnel, and optionally saves it to the router's configuration.

## Installation

KeeneticOS with Entware and an already configured WARP tunnel is required. The package includes [WARPSCOUT v0.19.0](https://github.com/vernette/warpscout/releases/tag/v0.19.0). Entware installs `jq`, `flock`, and `ca-bundle` automatically.

1. Enable HTTPS downloads for Entware, if not already available:

   ```sh
   opkg update
   opkg install wget-ssl ca-certificates
   ```

2. Add the package repository and install:

   ```sh
   mkdir -p /opt/etc/opkg
   echo "src/gz warpscout-keenetic https://drafteed.github.io/warpscout-keenetic" > /opt/etc/opkg/warpscout-keenetic.conf
   opkg update
   opkg install warpscout-keenetic
   ```

   The repository contains MIPSel (`mipsel-3.4`), MIPS (`mips-3.4`) and ARM64 (`aarch64-3.10`) packages. OPKG selects the compatible architecture automatically. Messages about incompatible architectures can be ignored if the correct package is downloaded. If HTTPS downloads fail, make sure Entware's TLS-enabled wget is first in PATH; see [Entware's HTTPS instructions](https://github.com/Entware/Entware/wiki/Using-HTTPS-with-opkg).

3. Register a scanner account once, unless `/opt/etc/warpscout/account.json` already contains a valid account:

   ```sh
   warpscout-keenetic register
   ```

   This command creates the scanner account with restrictive permissions and leaves an existing non-empty account file untouched. All monitors share the same account; the existing Keenetic WARP tunnel keys are not changed.

4. Review the default configuration in vi:

   ```sh
   warpscout-keenetic config
   ```

   The installer suggests a WAN using the IPv4 default route (or the Keenetic ISP interface when there is no default route). If detection is ambiguous or unsupported, WAN remains empty. Verify the suggested WAN, set TUNNEL to the correct Keenetic interface, and check PEER (the standard Cloudflare WARP peer public key is prefilled):

   ```sh
   ndmc -c "show interface Wireguard0"
   ```

5. Start the service manually after configuration:

   ```sh
   warpscout-keenetic start
   ```

   Installation does not start the service. Start validates each configuration, checks that the scanner account is valid JSON and nonempty, verifies that the WAN device exists and that the configured peer belongs to the tunnel, then starts the valid monitors. Entware runs the same checks on subsequent boots; the WAN device must exist at startup.

## Updating

```sh
opkg update
opkg install warpscout-keenetic
warpscout-keenetic start
```

You can also use `opkg upgrade warpscout-keenetic`. The account and edited configuration files are preserved. The upgrade stops the watchdog; review configuration changes before starting it again.

## Configuration

Each `.conf` file in `/opt/etc/warpscout/conf.d/` represents one tunnel. Copy `warp.conf` to add another tunnel; use a different `TUNNEL` in each file. Use `warpscout-keenetic config backup` to edit `backup.conf` (or specify its full filename). One WARP peer per monitored interface is supported.

| Setting | Default | Description |
| --- | --- | --- |
| WAN | Auto-detected or empty | Linux WAN interface |
| TUNNEL | Wireguard0 | Keenetic tunnel interface (edit to match your router) |
| PEER | Standard Cloudflare WARP key | WARP peer public key (verify against your tunnel) |
| CHECK_INTERVAL | 30 | Seconds between health checks |
| FAIL_THRESHOLD | 3 | Consecutive failed checks before recovery |
| RECOVERY_DELAY | 10 | Seconds to wait after switching and restarting the tunnel |
| PING_TARGETS | 1.1.1.1 9.9.9.9 | Space-separated ICMP targets; any reply means healthy |
| SCAN_INTERVAL | 43200 | Seconds between background scans (12 hours); 0 disables periodic scans, not initial or failure-triggered scans |
| CACHE_SIZE | 10 | Maximum number of cached endpoints |
| SAVE_CONFIG | yes | Save a verified replacement to Keenetic NDM |
| SCAN_ARGS | -p awg -n 1 -jt 2 | Space-separated WARPSCOUT scan arguments |

For example, set `SCAN_ARGS="-p awg -n 1 -jt 2 -exclude-node DME"` to exclude a specific Cloudflare node. Do not include scanner-managed arguments (`-a`, `-I`, `-P`, `-json`, `-no-report`). Do not use shell quoting inside the argument string; it is split on whitespace.

The service keeps independent caches, PIDs and health states in `/tmp/warpscout-keenetic/` (RAM). Scans and endpoint recovery transactions are serialized respectively across monitors. No periodic cache writes to persistent storage occur. NDM saves are global; `SAVE_CONFIG=no` skips the explicit save by that monitor but cannot prevent another service or administrator from saving the running configuration.

## Management

```sh
warpscout-keenetic restart
warpscout-keenetic check
ndmc -c "show log" | grep warpscout-keenetic
```

Logs are tagged with the config name and tunnel, e.g. `[warp/Wireguard0]`. To remove a monitor, rename or remove its config and restart the service. To stop the service:

```sh
warpscout-keenetic stop
```

The original `/opt/etc/init.d/S99warpscout-keenetic` service commands remain available. When migrating from the pre-package versions, manually transfer the settings from `/opt/etc/warpscout/keenetic.conf` into `conf.d/warp.conf`. The old file is not read. The bundled WARPSCOUT replaces a manually installed binary at `/opt/bin/warpscout`.

```sh
opkg remove warpscout-keenetic
rm -f /opt/etc/opkg/warpscout-keenetic.conf
```

## Building and publishing

On Linux with curl, GNU tar, gzip, and coreutils installed:

```sh
./build.sh
```

The build verifies the pinned upstream archives against SHA-256 digests and creates three `.ipk` files, the OPKG repository index, and checksums in `dist/`.

### Publishing releases

One-time GitHub setup:

- In **Settings → Pages**, choose **GitHub Actions** as the publishing source.
- In **Settings → Environments → github-pages**, allow deployment from release tags matching `v*` (add a tag rule if the environment restricts deployments).
- The release must allow assets to be uploaded after publication; do not enable immutable releases for this workflow.

For each release:

1. Update `VERSION` and push the source and workflow to the default branch.
2. On GitHub, open **Releases → Draft a new release**, choose or create a tag matching `VERSION` with the `v` prefix (e.g. `v0.2.3`), and select the commit containing that version.
3. Click **Publish release**. The workflow tests and builds the packages, uploads them to the published release and, if it is the latest stable release, deploys the OPKG repository to GitHub Pages.

Publishing a pre-release uploads packages to that release but does not update the stable OPKG repository. Creating a tag alone does not run the release workflow. The manual workflow dispatch runs the tests and builds artifacts without publishing.

The repository uses HTTPS and package checksums. The package index is not separately signed. Run `opkg update` before installing or upgrading so OPKG uses the current index.

Run the simulation tests with `python3 tests/test_mock.py`, `python3 tests/test_service.py`, `python3 tests/test_register.py`, and `python3 tests/test_cli.py` (requires jq and flock). After building, run `python3 tests/test_feed.py` to validate the repository index and packages.

WARPSCOUT is developed by [vernette](https://github.com/vernette/warpscout) and is distributed under its MIT license, included in the package.
