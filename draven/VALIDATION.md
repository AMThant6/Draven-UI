# Validation — Draven-UI 0.1.0

## Completed in the development environment
- Cloned and recorded upstream commit f53bbe8bb7017fab300507b5ba9d5f82b2b498e8.
- Node 26 frontend production build and TypeScript typecheck succeeded.
- Go 1.27.5 amd64 CGO build succeeded with the embedded frontend.
- Official Xray Core v26.12.22 Linux amd64 archive SHA-256 verified against the upstream digest.
- A local isolated instance using a temporary SQLite database, local TLS certificate and Xray Core started successfully; Xray reported its running version, panel HTTPS returned 200 and subscription HTTPS handshake worked (404 at empty root is expected with no subscription).
- HTTPS login with test credentials succeeded; authenticated server-management route returned 200.
- Host management API returned 404 to anonymous requests, and blocked POST without CSRF (403).
- Managed update endpoint reported managed channel, not upstream tracking.
- Removed sponsor endpoint returned 404.
- Eight Python host-management tests passed: validation, SQLite backup/restore, archive path safety, checksum verification, downgrade rejection, firewall rules, successful update, and simulated rollback.
- Release tar member whitelist and SHA-256 verification.
- Shell syntax checks passed.

## Not tested or not yet verified
- Actual installation on a systemd VPS/VM, UFW changes, Cloudflare/ACME issuance, certificate renewal, native TLS transition and real service rollback. These operations need isolated integration testing.
- Full visual browser test: local Chromium executable was missing and Playwright browser download was unavailable; production frontend build/typecheck and authenticated page HTTP smoke were completed instead.
- VPN user connection/throughput, cross-platform support beyond amd64, stress tests, real-world security audit, migration of existing servers, signed release feed.
- No guarantee of faster VPN throughput or lower overall RAM/CPU yet; measurable optimization targets need a baseline.
