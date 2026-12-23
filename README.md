# Draven-UI 0.1.0 — development preview

Ad-free, independently branded VPN server control panel based on 3X-UI GPL-3.0.
Upstream snapshot: `f53bbe8bb7017fab300507b5ba9d5f82b2b498e8`, upstream version 3.13.0 (2026-12-23).
The internal Go module and database name remain compatible with upstream. Draven's own release number appears under **Server management** and in `dravenctl version`.

## Start here

- [Install / update / recover](draven/DEPLOYMENT.md)
- [Development and release instructions](draven/DEVELOPMENT.md)
- [Original upstream README](README.upstream.md)
- [GPL-3.0 licence](LICENSE)

The first preview is intended for a clean Ubuntu/Debian **test VPS or VM**. Do not run it on a live 3X-UI installation. Migration, remote auto-update feeds, and full production qualification are not implemented. Upstream's original install/update scripts are reference files and must not be used for Draven. Use only the Draven installer and dravenctl.

### What changed
Sponsor placements and public sponsor routes are removed; the sidebar, login and palette use a distinct charcoal/teal Draven theme. Upstream panel self-update is disabled so it cannot overwrite the fork. The existing inbound/client/subscription/Xray UI and backend are retained; a new Server management page provides Cloudflare DNS-01 certificate provisioning, additive UFW sync, private SQLite backups, and verified staged releases. TLS configuration failures now fail closed rather than silently serving HTTP. Device policy has not been extended.

No throughput, memory or latency improvement is claimed without measurement. No paid promotional service or third-party ad request is used by the modified dashboard. Separate upstream connectivity and core update features can still make network requests when used.

### License and attribution
Copyright and original attribution remain in the source. The project is distributed under GPL-3.0; corresponding modified source is supplied alongside the binary release. Xray Core is obtained from the official XTLS project, pinned to the upstream version; its license and source link accompany the distribution. Original icons/assets and retained framework components remain subject to their licences.

## Quick online installation

**Test VPS only — Ubuntu 22.04+ / Debian 12+, Linux AMD64.** This first preview refuses existing X-UI installations. Review the installer and the release notes, then run this installer-only revision (the binary remains pinned to v0.1.0):

```bash
curl -fsSL https://raw.githubusercontent.com/AMThant6/Draven-UI/main/draven/install-online.sh -o /tmp/draven-install.sh && sudo bash /tmp/draven-install.sh --enable-ufw
```

The bootstrap downloads the tagged v0.1.0 release ZIP, checks its pinned SHA-256, and uses the revised, commit-pinned installer with its own SHA-256. These are integrity checks, not an independent signature; the starting bootstrap should be reviewed or pinned to a trusted commit. Direct HTTPS on TCP 8443 is the default: the installer prints the clickable public-IP URL, generated credentials and temporary self-signed certificate fingerprint. Verify the fingerprint, change credentials in Panel Settings → Security, and configure trusted Domain & TLS. Use `--public-ip YOUR_VPS_IP` for NAT or `--local-only` to opt into the SSH tunnel. Provider firewalls remain manual.

Existing original v0.1.0 test servers can convert once using the reviewed [public access converter](draven/enable-public-access.py) (run as root with `--public-ip YOUR_VPS_IP`). It rotates the password before exposing the dashboard and keeps subscriptions/inbounds intact.

For future binary updates, download the approved release tarball and its trusted checksum, stage it using `sudo dravenctl stage`, then apply it via Server management.
