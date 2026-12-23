#!/usr/bin/env bash
# Install a local, previously obtained Draven-UI release; fresh servers only.
set -Eeuo pipefail
umask 077
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
enable_ufw=false
local_only=false
public_ip=""
while (( $# )); do
  case "$1" in
    --enable-ufw) enable_ufw=true ;;
    --local-only) local_only=true ;;
    --public-ip) shift; [[ $# -gt 0 ]] || { echo "Missing IPv4"; exit 2; }; public_ip="$1" ;;
    *) echo "Usage: sudo bash install.sh [--enable-ufw] [--public-ip IPv4 | --local-only]"; exit 2;;
  esac
  shift
done
if "$local_only" && [[ -n "$public_ip" ]]; then echo "Choose --local-only or --public-ip, not both."; exit 2; fi
[[ $EUID -eq 0 ]] || { echo "Run with sudo."; exit 1; }
[[ -f /etc/os-release ]] || exit 1
. /etc/os-release
[[ "$ID" == ubuntu || "$ID" == debian ]] || { echo "Only Ubuntu and Debian are supported."; exit 1; }
glibc="$(getconf GNU_LIBC_VERSION | awk '{print $2}')"
[[ "$(printf '%s\n' 2.34 "$glibc" | sort -V | head -1)" == 2.34 ]] || { echo "This release needs glibc 2.34 or newer (Ubuntu 22.04+, Debian 12+)."; exit 1; }
[[ "$(ps -p 1 -o comm=)" == systemd ]] || { echo "A systemd-based VPS is required."; exit 1; }
for path in /etc/x-ui /usr/local/x-ui /usr/local/lib/draven-ui /etc/systemd/system/draven-ui.service /etc/systemd/system/x-ui.service; do
  [[ ! -e "$path" ]] || { echo "Existing panel or incomplete installation at $path. No changes applied. This installer is fresh-only."; exit 1; }
done
arch="$(uname -m)"
case "$arch" in x86_64) arch=amd64;; aarch64) arch=arm64;; *) echo "Unsupported CPU: $arch"; exit 1;; esac
artifact="draven-ui-linux-$arch.tar.gz"
[[ -f "$here/$artifact" && -f "$here/SHA256SUMS" && -f "$here/host.py" ]] || { echo "Release files are missing."; exit 1; }
(cd "$here"; sha256sum --check --ignore-missing SHA256SUMS)
# Ensure exact selected artifact was in the manifest, not just unrelated files.
grep -Eq "^[[:xdigit:]]{64}  $artifact$" "$here/SHA256SUMS" || { echo "Artifact hash missing."; exit 1; }
echo "Installing dependencies..."
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y ca-certificates curl openssl python3 python3-certbot-dns-cloudflare certbot ufw iproute2
# Direct HTTPS is the default. Use a globally routable IPv4; on NAT hosts
# supply the provider's actual public address explicitly, before configuring UFW.
listen="127.0.0.1"
url_host=localhost
san="DNS:localhost,IP:127.0.0.1"
if ! "$local_only"; then
  public_ip="$(python3 - "$public_ip" "${SSH_CONNECTION:-}" "$(hostname -I)" <<'PYIP'
import ipaddress, sys
specified, ssh, local = sys.argv[1:]
candidates = [specified] if specified else ssh.split()[2:3] + local.split()
for candidate in candidates:
    try:
        addr = ipaddress.IPv4Address(candidate)
    except ValueError:
        continue
    if addr.is_global and not addr.is_multicast and not addr.is_reserved:
        print(addr)
        break
else:
    sys.exit("Public IPv4 not detected or invalid. Use --public-ip YOUR_VPS_IP or --local-only.")
PYIP
)"
  listen=0.0.0.0
  url_host="$public_ip"
  san="$san,IP:$public_ip"
fi
# Detect conflicts without changing firewall state.
for port in 8443 2096; do
  if ss -H -lnt "sport = :$port" | grep -q .; then echo "TCP $port already has a listener. Aborting."; exit 1; fi
done
# UFW automation is opt-in if inactive. Never reset rules or overwrite policies.
export LC_ALL=C
if ! ufw status | grep -q '^Status: active'; then
  if ! "$enable_ufw"; then
    echo "UFW is inactive. Review existing networking, then re-run with --enable-ufw on a fresh VPS."
    exit 1
  fi
fi
if ! ufw status | grep -q '^Status: active'; then
  # Permit ALL detected SSH listener ports and the current SSH connection's port.
  ssh_ports=()
  if [[ -n "${SSH_CONNECTION:-}" ]]; then read -r _ _ _ current_port <<< "$SSH_CONNECTION"; ssh_ports+=("$current_port"); fi
  if command -v sshd >/dev/null; then
    mapfile -t detected < <(sshd -T 2>/dev/null | awk '$1=="port"{print $2}')
    ssh_ports+=("${detected[@]}")
  fi
  if [[ ${#ssh_ports[@]} -eq 0 ]]; then echo "Unable to detect SSH port; refusing to activate UFW."; exit 1; fi
  for p in "${ssh_ports[@]}"; do
    [[ "$p" =~ ^[0-9]+$ ]] && ((p>=1 && p<=65535)) || { echo "Invalid SSH port"; exit 1; }
    ufw allow "$p/tcp" comment 'Preserve SSH'
  done
  ufw default deny incoming
  ufw default allow outgoing
  ufw --force enable
fi
stage="$(mktemp -d)"
trap 'rm -rf "$stage"' EXIT
# Reuse the host manager's restricted extraction, never tar directly into /.
python3 - "$here/host.py" "$here/$artifact" "$stage" <<'PY'
import importlib.util, pathlib, sys
spec=importlib.util.spec_from_file_location("host",sys.argv[1]); m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
m.safe_package(pathlib.Path(sys.argv[2]),pathlib.Path(sys.argv[3]))
PY
[[ -x "$stage/x-ui/bin/xray-linux-$arch" ]] || { echo "VPN engine missing"; exit 1; }
mkdir -p /etc/x-ui/draven /usr/local/lib/draven-ui /var/log/x-ui
chmod 700 /etc/x-ui /etc/x-ui/draven /usr/local/lib/draven-ui /var/log/x-ui
mv "$stage/x-ui" /usr/local/x-ui
install -m 755 /usr/local/x-ui/host.py /usr/local/lib/draven-ui/host.py
rm /usr/local/x-ui/host.py
install -m 755 "$here/dravenctl" /usr/local/bin/dravenctl
install -m 644 "$here/draven-ui.service" /etc/systemd/system/draven-ui.service
install -m 644 "$here/draven-firewall.service" /etc/systemd/system/draven-firewall.service
install -m 644 "$here/draven-firewall.timer" /etc/systemd/system/draven-firewall.timer
install -d -m 755 /etc/letsencrypt/renewal-hooks/deploy
install -m 755 "$here/renew-hook.sh" /etc/letsencrypt/renewal-hooks/deploy/draven-ui
# Keep the upstream internal name (x-ui.db / bin paths) for compatibility, not branding.
openssl req -x509 -newkey rsa:3072 -nodes -days 14 -subj "/CN=$url_host" -addext "subjectAltName=$san" -keyout /etc/x-ui/draven/bootstrap.key -out /etc/x-ui/draven/bootstrap.crt >/dev/null 2>&1
password="$(openssl rand -hex 24)"
base="/$(openssl rand -hex 12)/"
result="$(cd /usr/local/x-ui; ./x-ui setting -port 8443 -listenIP "$listen" -username admin -password "$password" -webBasePath "$base" -webCert /etc/x-ui/draven/bootstrap.crt -webCertKey /etc/x-ui/draven/bootstrap.key)"
[[ "$result" == *"Username and password updated successfully"* ]] || { echo "Initial credential setup failed; panel not started."; exit 1; }
# Configure the subscription service privately until a trusted certificate is issued.
python3 - "$here/host.py" "$listen" "$base" <<'PY'
import importlib.util,sys
spec=importlib.util.spec_from_file_location("host",sys.argv[1]); m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
st=m.settings()
if any(st.get(k)!=v for k,v in {
    "webListen":sys.argv[2],"webBasePath":sys.argv[3],"webPort":"8443",
    "webCertFile":"/etc/x-ui/draven/bootstrap.crt","webKeyFile":"/etc/x-ui/draven/bootstrap.key"
}.items()):
    sys.exit("Initial panel settings could not be verified; panel not started.")
m.write_settings({"subListen":"127.0.0.1","subPort":"2096","subEnable":"true","subCertFile":"/etc/x-ui/draven/bootstrap.crt","subKeyFile":"/etc/x-ui/draven/bootstrap.key"})
PY
touch /etc/x-ui/draven/installed /etc/x-ui/draven/auto-firewall
systemctl daemon-reload
systemctl enable --now draven-ui.service
python3 - "$here/host.py" <<'PY'
import importlib.util,sys
spec=importlib.util.spec_from_file_location("host",sys.argv[1]); m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
m.wait_healthy(m.settings())
PY
if ! "$local_only"; then
  ufw allow 8443/tcp comment 'Draven-UI HTTPS'
fi
systemctl enable --now draven-firewall.timer
systemctl enable --now certbot.timer
echo
echo "Draven-UI $(cat /usr/local/x-ui/draven-version) installed."
echo "Login credentials: admin / $password"
if "$local_only"; then
  ip="$(hostname -I | awk '{print $1}')"
  if [[ -n "${SSH_CONNECTION:-}" ]]; then read -r _ _ ip ssh_port <<< "$SSH_CONNECTION"; else ssh_port=22; fi
  echo "Local-only mode: ssh -p $ssh_port -L 8443:127.0.0.1:8443 YOUR_SSH_USER@$ip"
fi
echo "Dashboard URL: https://$url_host:8443$base"
echo "Temporary self-signed certificate (verify its fingerprint before accepting in your browser):"
openssl x509 -in /etc/x-ui/draven/bootstrap.crt -noout -sha256 -fingerprint
echo "Change the initial credentials in Panel Settings > Security. Configure trusted HTTPS in Server management > Domain & TLS."
echo "VPN inbound: create port 443 in the Inbounds page. UFW sync runs within 30-60 seconds."
echo "External/cloud firewall rules are not changed."
