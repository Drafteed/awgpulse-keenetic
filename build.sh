#!/bin/sh
set -eu
cd "$(dirname "$0")"
version=${VERSION:-0.0.0-dev}
case "$version" in
    *[!0-9A-Za-z.-]*|[!0-9]*) echo "Invalid package version" >&2; exit 1;;
esac
warpscout_version=0.19.0
name=warpscout-keenetic
cache=${DOWNLOAD_DIR:-"$PWD/.downloads"}
mkdir -p "$cache" dist
cache=$(cd "$cache" && pwd)
root=$PWD
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
trap 'exit 1' INT TERM
rm -f dist/"${name}"_*.ipk
: > dist/Packages

for platform in mips-3.4:mips mipsel-3.4:mipsle aarch64-3.10:arm64; do
    arch=${platform%:*}
    upstream=${platform#*:}
    asset=warpscout_${warpscout_version}_linux_$upstream.tar.gz
    if [ ! -f "$cache/$asset" ]; then
        curl -fL --retry 3 "https://github.com/vernette/warpscout/releases/download/v$warpscout_version/$asset" -o "$cache/$asset.tmp"
        mv "$cache/$asset.tmp" "$cache/$asset"
    fi
    (cd "$cache" && grep -F "  $asset" "$root/packaging/warpscout.sha256" | sha256sum -c -)
    mkdir -p "$tmp/data" "$tmp/control"
    cp -a files/. "$tmp/data/"
    tar -xOzf "$cache/$asset" warpscout > "$tmp/data/opt/bin/warpscout"
    chmod 755 "$tmp/data/opt/bin/warpscout"
    mkdir -p "$tmp/data/opt/share/warpscout-keenetic"
    cp LICENSE packaging/WARPSCOUT-LICENSE "$tmp/data/opt/share/warpscout-keenetic/"
    cp packaging/preinst packaging/postinst packaging/prerm "$tmp/control/"
    printf '%s\n' /opt/etc/warpscout/conf.d/warp.conf > "$tmp/control/conffiles"
    size=$(du -sb "$tmp/data" | cut -f1)
    cat > "$tmp/control/control" <<CONTROL
Package: $name
Version: $version
Architecture: $arch
Depends: jq, flock, ca-bundle
Section: net
Priority: optional
Installed-Size: $size
Description: WARP endpoint watchdog for KeeneticOS (includes WARPSCOUT $warpscout_version).
CONTROL
    tar -czf "$tmp/control.tar.gz" --owner=0 --group=0 --numeric-owner -C "$tmp/control" .
    tar -czf "$tmp/data.tar.gz" --owner=0 --group=0 --numeric-owner -C "$tmp/data" .
    printf '2.0\n' > "$tmp/debian-binary"
    filename=${name}_${version}_${arch}.ipk
    tar -czf "dist/$filename" --owner=0 --group=0 --numeric-owner -C "$tmp" ./debian-binary ./data.tar.gz ./control.tar.gz
    cat "$tmp/control/control" >> dist/Packages
    printf 'Filename: %s\nSize: %s\nSHA256sum: %s\n\n' "$filename" "$(wc -c < "dist/$filename" | tr -d ' ')" "$(sha256sum "dist/$filename" | cut -d' ' -f1)" >> dist/Packages
    rm -rf "$tmp/data" "$tmp/control"
done
gzip -n -c dist/Packages > dist/Packages.gz
(cd dist && sha256sum ./*.ipk Packages.gz > SHA256SUMS)

cat > dist/index.html <<HTML
<!doctype html>
<html lang="en">
<meta charset="utf-8">
<title>WARPSCOUT Keenetic opkg repository</title>
<h1>WARPSCOUT Keenetic $version</h1>
<p>Entware package repository for mipsel-3.4, mips-3.4 and aarch64-3.10.</p>
<p><a href="Packages.gz">Package index</a> · <a href="https://github.com/drafteed/warpscout-keenetic#installation">Installation instructions</a></p>
</html>
HTML
