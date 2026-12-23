#!/usr/bin/env bash
# Builds a native release on a supported Linux build host.
set -euo pipefail
cd "$(dirname "$0")/.."
root="$PWD"
arch="$(uname -m)"
case "$arch" in
 x86_64) arch=amd64; asset=Xray-linux-64.zip;;
 aarch64) arch=arm64; asset=Xray-linux-arm64-v8a.zip;;
 *) echo "Unsupported architecture"; exit 1;;
esac
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
out="$root/dist-draven"
mkdir -p "$out" "$tmp/x-ui/bin"
(cd frontend; npm ci --no-audit --no-fund; npm run build; npm run typecheck)
CGO_ENABLED=1 go build -trimpath -ldflags="-s -w" -o "$tmp/x-ui/x-ui" .
(cd draven; python3 -m unittest -v test_host.py)
url="https://github.com/XTLS/Xray-core/releases/download/v26.12.22/$asset"
curl -fsSL --retry 3 "$url" -o "$tmp/xray.zip"
curl -fsSL --retry 3 "$url.dgst" -o "$tmp/xray.dgst"
expected="$(awk '/^SHA2-256=/ {print $2}' "$tmp/xray.dgst")"
[[ "$expected" =~ ^[[:xdigit:]]{64}$ ]] || { echo "Invalid upstream Xray digest"; exit 1; }
echo "$expected  $tmp/xray.zip" | sha256sum -c -
unzip -j "$tmp/xray.zip" xray geoip.dat geosite.dat -d "$tmp/x-ui/bin"
mv "$tmp/x-ui/bin/xray" "$tmp/x-ui/bin/xray-linux-$arch"
unzip -p "$tmp/xray.zip" LICENSE > "$out/XRAY-LICENSE"
chmod 755 "$tmp/x-ui/bin/xray-linux-$arch"
cp draven/host.py "$tmp/x-ui/host.py"
cp draven/VERSION "$tmp/x-ui/draven-version"
artifact="draven-ui-linux-$arch.tar.gz"
tar -C "$tmp" -czf "$out/$artifact" x-ui
(cd "$out"; sha256sum "$artifact" > SHA256SUMS)
for f in install.sh host.py dravenctl draven-ui.service draven-firewall.service draven-firewall.timer renew-hook.sh DEPLOYMENT.md; do cp "draven/$f" "$out/"; done
cp LICENSE "$out/LICENSE"
printf 'Xray source: https://github.com/XTLS/Xray-core/tree/v26.12.22\n3X-UI source: https://github.com/MHSanaei/3x-ui/tree/f53bbe8bb7017fab300507b5ba9d5f82b2b498e8\nDraven corresponding source: distributed ZIP alongside this bundle.\n' > "$out/SOURCE.txt"
echo "Release files ready: $out"
