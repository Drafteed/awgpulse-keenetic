#!/bin/sh
set -eu
cd "$(dirname "$0")"
version=${VERSION:-0.0.0-dev}
case "$version" in
    *[!0-9A-Za-z.-]*|[!0-9]*) echo "Invalid package version" >&2; exit 1;;
esac
name=warpscout-keenetic
mkdir -p dist
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
trap 'exit 1' INT TERM
rm -f dist/"${name}"_*.ipk
: > dist/Packages

mkdir -p "$tmp/data/opt/share/$name" "$tmp/control"
cp -a files/. "$tmp/data/"
cp LICENSE packaging/WARPSCOUT-LICENSE "$tmp/data/opt/share/$name/"
cp packaging/preinst packaging/postinst packaging/prerm "$tmp/control/"
printf '%s\n' /opt/etc/warpscout/conf.d/warp.conf > "$tmp/control/conffiles"
printf '2.0\n' > "$tmp/debian-binary"

chmod 755 "$tmp/data/opt/bin/$name" "$tmp/data/opt/etc/init.d/S99$name" "$tmp/control/"*inst "$tmp/control/prerm"
chmod 644 "$tmp/data/opt/etc/warpscout/conf.d/warp.conf" "$tmp/data/opt/share/$name/"*
size=$(du -sb "$tmp/data" | cut -f1)
cat > "$tmp/control/control" <<CONTROL
Package: $name
Version: $version
Architecture: all
Depends: wireguard-tools, flock
Section: net
Priority: optional
Installed-Size: $size
Description: WARP endpoint watchdog for KeeneticOS.
CONTROL
tar -czf "$tmp/control.tar.gz" --owner=0 --group=0 --numeric-owner -C "$tmp/control" .
tar -czf "$tmp/data.tar.gz" --mode='u+rwX,go+rX,go-w' --owner=0 --group=0 --numeric-owner -C "$tmp/data" .
filename=${name}_${version}_all.ipk
tar -czf "dist/$filename" --owner=0 --group=0 --numeric-owner -C "$tmp" ./debian-binary ./data.tar.gz ./control.tar.gz
cat "$tmp/control/control" >> dist/Packages
printf 'Filename: %s\nSize: %s\nSHA256sum: %s\n\n' "$filename" "$(wc -c < "dist/$filename" | tr -d ' ')" "$(sha256sum "dist/$filename" | cut -d' ' -f1)" >> dist/Packages
gzip -n -c dist/Packages > dist/Packages.gz
(cd dist && sha256sum ./*.ipk Packages.gz > SHA256SUMS)

cat > dist/index.html <<HTML
<!doctype html>
<html lang="en">
<meta charset="utf-8">
<title>WARPSCOUT Keenetic opkg repository</title>
<h1>WARPSCOUT Keenetic $version</h1>
<p>Entware package repository for KeeneticOS with wireguard-tools.</p>
<p><a href="Packages.gz">Package index</a> · <a href="https://github.com/drafteed/warpscout-keenetic#installation">Installation instructions</a></p>
</html>
HTML
