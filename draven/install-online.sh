#!/usr/bin/env bash
# Pinned, official Draven-UI release bootstrap. For fresh Ubuntu/Debian VPS only.
set -euo pipefail
umask 077
[[ $EUID -eq 0 ]] || { echo "Run with sudo."; exit 1; }
# The reviewed local installer validates --enable-ufw, --public-ip and --local-only.
tag="v0.1.0"
# Installer-only revision: keep the published v0.1.0 binary release intact.
installer_ref="e055901fdf33c6b8500167644903826b034c58c2"
installer_sha="253017d1551759c62c63af798727d29ac875b035951b76d84270237058ea77bd"
release_sha="02bf042f0fbab96d2a8eb74b3f8c822b4919402e941b156ac9afb8b5806e7bb1"
repository="AMThant6/Draven-UI"
case "$(uname -m)" in
  x86_64) arch=amd64;;
  *) echo "This release currently supports AMD64 Linux only."; exit 1;;
esac
for cmd in curl sha256sum python3; do
  command -v "$cmd" >/dev/null || { echo "Install $cmd first."; exit 1; }
done
asset="Draven-UI-${tag#v}-Linux-${arch}.zip"
url="https://github.com/$repository/releases/download/$tag"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
echo "Downloading Draven-UI $tag..."
curl --proto '=https' --tlsv1.2 -fsSL --retry 3 -o "$tmp/$asset" "$url/$asset"
curl --proto '=https' --tlsv1.2 -fsSL --retry 3 -o "$tmp/${asset}.sha256" "$url/${asset}.sha256"
expected="$(awk 'NR==1{print $1}' "$tmp/${asset}.sha256")"
[[ "$expected" == "$release_sha" ]] || { echo "Release checksum differs from the pinned digest."; exit 1; }
printf '%s  %s\n' "$expected" "$tmp/$asset" | sha256sum --check -
# Unpack only expected flat release files. No archives are extracted as root
# into a system directory; install.sh checks the internal tarball too.
python3 - "$tmp/$asset" "$tmp/release" <<'PY'
import pathlib, sys, zipfile, stat
src, dest = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
allowed={"draven-ui-linux-amd64.tar.gz","SHA256SUMS","install.sh","host.py","dravenctl","draven-ui.service",
"draven-firewall.service","draven-firewall.timer","renew-hook.sh","DEPLOYMENT.md","VALIDATION.md","LICENSE","XRAY-LICENSE","SOURCE.txt"}
dest.mkdir(mode=0o700)
seen=set(); total=0
with zipfile.ZipFile(src) as z:
    for member in z.infolist():
        if member.filename not in allowed or member.filename in seen or member.is_dir() or stat.S_ISLNK(member.external_attr >> 16):
            raise ValueError("Unexpected release member")
        total+=member.file_size
        if total>300*1024*1024: raise ValueError("Release too large")
        seen.add(member.filename)
        with z.open(member) as f,(dest/member.filename).open("xb") as out:
            import shutil
            shutil.copyfileobj(f,out)
if not {"install.sh","SHA256SUMS","draven-ui-linux-amd64.tar.gz","host.py"}.issubset(seen):
    raise ValueError("Required release files missing")
PY
echo "Release integrity verified. Fetching the reviewed direct-access installer."
curl --proto '=https' --tlsv1.2 -fsSL --retry 3 -o "$tmp/revised-install.sh" "https://raw.githubusercontent.com/$repository/$installer_ref/draven/install.sh"
printf '%s  %s\n' "$installer_sha" "$tmp/revised-install.sh" | sha256sum --check -
cd "$tmp/release"
cp "$tmp/revised-install.sh" install.sh
bash install.sh "$@"
