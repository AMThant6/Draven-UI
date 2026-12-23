# Draven-UI 0.1.0 — development preview

Ad-free, independently branded VPN server control panel based on 3X-UI GPL-3.0.
Upstream snapshot: `f53bbe8bb7017fab300507b5ba9d5f82b2b498e8`, upstream version 3.13.0 (2026-12-23).
The internal Go module and database name remain compatible with upstream. Draven's own release number appears under **Server management** and in `dravenctl version`.

## Start here

- [Install / update / recover](draven/DEPLOYMENT.md)
- [Development and release instructions](draven/DEVELOPMENT.md)
- [Original upstream README](README.upstream.md)
- [GPL-3.0 licence](LICENSE)

The first preview is intended for a clean Ubuntu/Debian **test VPS or VM**. Do not run it on a live 3X-UI installation. Migration, remote auto-update feeds, and full production qualification are not implemented. Upstream's original install/update scripts are reference files and must not be used for Draven. Use only the bundled Draven installer and dravenctl.

### What changed
Sponsor placements and public sponsor routes are removed; the sidebar, login and palette use a distinct charcoal/teal Draven theme. Upstream panel self-update is disabled so it cannot overwrite the fork. The existing inbound/client/subscription/Xray UI and backend are retained; a new Server management page provides Cloudflare DNS-01 certificate provisioning, additive UFW sync, private SQLite backups, and verified staged releases. TLS configuration failures now fail closed rather than silently serving HTTP. Device policy has not been extended.

No throughput, memory or latency improvement is claimed without measurement. No paid promotional service or third-party ad request is used by the modified dashboard. Separate upstream connectivity and core update features can still make network requests when used.

### License and attribution
Copyright and original attribution remain in the source. The project is distributed under GPL-3.0; corresponding modified source is supplied alongside the binary release. Xray Core is obtained from the official XTLS project, pinned to the upstream version; its license and source link accompany the distribution. Original icons/assets and retained framework components remain subject to their licences.

## Quick online installation

**Test VPS only — Ubuntu 22.04+ / Debian 12+, Linux AMD64.** This first preview refuses existing X-UI installations. Review the installer and the release notes, then run this pinned-version command:

```bash
curl -fsSL https://raw.githubusercontent.com/AMThant6/Draven-UI/v0.1.0/draven/install-online.sh -o /tmp/draven-install.sh && sudo bash /tmp/draven-install.sh --enable-ufw
```

The bootstrap downloads the release ZIP from the tagged GitHub Release, verifies its published SHA-256, then invokes the local release installer. This is integrity verification against the trusted repository's published checksum, **not an independent signature**. The installer prints the private initial credentials and SSH-tunnel URL. Cloud firewall rules remain manual. For future updates, download the approved release tarball and its trusted checksum, stage it using `sudo dravenctl stage`, then apply it via Server management.
