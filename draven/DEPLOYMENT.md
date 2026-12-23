# Install Draven-UI on a test VPS

## Requirements
- Fresh Ubuntu 22.04+ or Debian 12+ Linux with glibc 2.34+, systemd, root access, public IPv4, one or more SSH ports, approximately 2 GB RAM and adequate free disk.
- A Draven-UI release bundle for your server architecture. The initial bundle targets Linux amd64.
- Firewall control on the server (UFW). Provider-level firewall rules in Vultr or another cloud are separate.
- A domain and Cloudflare DNS API token for automatic certificate setup. Scope the token to DNS Edit and Zone Read for the selected zone.

## One command after extracting the trusted release bundle
Upload/extract the release ZIP on the **test VPS**, enter that extracted release directory, then run:

```bash
sudo bash install.sh --enable-ufw
```

The switch authorizes enabling UFW on an otherwise fresh machine. It preserves detected SSH ports and does not reset an active firewall's policy. Do not use that switch to convert a host with existing production networking. If UFW is active already, `sudo bash install.sh` suffices.

The installer checks the bundled checksum, installs dependencies from the OS package repositories, refuses existing panel paths and conflicting listeners, initialises secure random credentials/base path, generates a 14-day local bootstrap TLS certificate, enables systemd services and checks panel/subscription availability. It prints the login, SSH tunnel command, URL and certificate fingerprint. Existing 3X-UI installs are intentionally refused.

### First browser login
The bootstrap intentionally binds to loopback until trusted TLS is provisioned. Use the printed SSH tunnel and verify the certificate fingerprint before accepting the browser's self-signed certificate. Example from your computer:

```bash
ssh -L 8443:127.0.0.1:8443 user@YOUR_VPS_IP
```

Open the precise URL printed by the installer, e.g. `https://localhost:8443/<random-path>/`. Keep that URL and initial password private. Change the password and enable TOTP via panel security settings.

### Domain setup
1. In **Server management → Domain & TLS**, enter your public domain, email and scoped Cloudflare token.
2. For optional A record creation, enter the Cloudflare Zone ID and VPS public IPv4. Existing conflicting/proxied records are refused, never overwritten. If you leave both blank, ensure your existing DNS-only A record already points to the server. Test DNS externally before applying. IPv6/AAAA and other providers are not yet managed automatically.
3. Confirm. Certbot will request a DNS-01 certificate and store credentials in a root-only file for renewal. If validation succeeds, the panel and subscription service are reconfigured to use native HTTPS, with rollback of the database if startup fails.
4. After the job succeeds, open **https://YOUR_DOMAIN:8443/<same-random-path>/**.
5. The subscription service listens on HTTPS port 2096, using the same certificate. Certbot's systemd renewal timer and deploy hook restart the panel on renewal. A restart can interrupt VPN traffic briefly.

Native TLS avoids HAProxy overhead and conflicts in this initial layout; no reverse proxy or port 80 is required. Existing HAProxy conversion is deferred.

### VPN clients
Create an inbound in the retained Inbounds screen. Default proposed client port: TCP 443 for VLESS, subject to availability; other protocols/ports are configurable. Actual VPN traffic reaches Xray directly, not the panel. UFW sync runs every 30 seconds and only adds rules for enabled local public inbounds with matching listening sockets. Some protocol/transport combinations, custom addresses, port ranges and other firewall backends require manual review. Never expose internal APIs or insecure HTTP/SOCKS proxies automatically. UFW management is additive; use administrative review for obsolete rule removal. Open corresponding cloud-provider rules separately.

| Service | Port | Note |
|---|---:|---|
| SSH | existing | preserved |
| VPN | 443 or selected port | inbound-specific, TCP/UDP |
| Panel | 8443 TCP | loopback until domain setup |
| Subscription | 2096 TCP | loopback until domain setup |
| HTTP-01 | none | DNS-01 used |

## Backups & updates
Use Server management → Backups for a consistent SQLite snapshot. Backups live in `/etc/x-ui/draven/backups/`, owner read/write only. Copy them off-server using a secure method. They contain private client and administrator information. More complete disaster recovery also requires the root-protected `/etc/x-ui`, `/etc/letsencrypt` and relevant systemd data/config; keep those safe.

For a subsequent version, download the release archive and obtain its trusted SHA-256 independently (e.g. from the maintainer's authenticated release). Stage it:

```bash
sudo dravenctl stage draven-ui-linux-amd64.tar.gz <trusted_sha256>
```

Then click **Server management → Draven-UI updates → Apply staged update**. The updater validates archive members, refuses downgrades, verifies package integrity, stops the service, saves the database and previous binaries, applies the package, checks actual panel and subscription listeners, then rolls back on a failed health check. This is not a signed online update channel; a future release service must implement signed manifests and key management. The first installer reads checksums from the trusted local bundle, not an independent signature. Never use hashes from unknown/untrusted sites.

Recovery and diagnosis:

```bash
sudo dravenctl status
sudo dravenctl version
sudo dravenctl logs
sudo dravenctl backup
sudo systemctl status draven-ui
sudo journalctl -u draven-host-job.service -u draven-firewall.service --since today
```

If a failed initial install created files, inspect the error and logs. The installer refuses a rerun rather than overwrite state. Use a clean VM snapshot or remove the incomplete installation only after preserving any data. Do not edit the database while running. Production migration and restore automation are future work.

## Validation limits
This preview is not a security-audited production release. The code and package have local tests, but external certificate issuance, UFW/systemd effects, full VPN throughput, and rollback with real systemd need a clean VM integration test. Do not deploy to your working Vultr server before a successful test installation.
