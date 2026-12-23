# Development

The entire upstream source is retained, with a small Draven-specific layer:
- `frontend/src/pages/draven/` — React server management screen.
- `internal/web/controller/draven.go` — browser-session-only, CSRF-protected host API.
- `draven/host.py` — root-managed allowlisted operations.
- `draven/install.sh`, `draven/dravenctl`, `draven/*.service`, `draven/*.timer` — installer, management and service configuration.
- `draven/VERSION` — independent semantic release version.

Prerequisites from upstream lockfiles: Go 1.27.5, Node 26, npm 11, C toolchain, Python 3, unzip, curl.

```bash
cd frontend && npm ci && npm run build && npm run typecheck && cd ..
go build -trimpath -ldflags="-s -w" -o x-ui .
cd draven && python3 -m unittest -v test_host.py && cd ..
```

Build a fresh release for the current Linux architecture:
```bash
bash draven/build-release.sh
```

Output goes to `dist-draven/`. The bundle includes the installer and checksummed archive; corresponding source must accompany each release. Build on the target architecture for correct CGO/SQLite linking. Do not use upstream's original installer, updater, containers or publishing workflows to deploy this fork. Retain upstream Git commit for comparison and manually merge upstream patches, then re-run tests.

## Release policy
1. Create a new branch and bump `draven/VERSION` (strictly increasing).
2. Merge and audit upstream changes; keep custom endpoints and sponsor removal.
3. Run tests, typecheck, Go build and VM installation; compare server resource usage against baseline, test TLS/renewal and subscription client imports.
4. Build on Debian/Ubuntu compatible with target OS; validate package checksum and archive. Publish source, release ZIP and SHA-256 through an authenticated repository. Use trusted, ideally signed release manifests in future.
5. Stage on a test server, install from dashboard, test rollback, then schedule production update.

The initial version does not automatically publish to GitHub or check for online updates. The dashboard can apply a verified staged release without losing the settings and clients in the database.

## Known gaps / next milestones
- Validate real systemd, UFW, certificate setup and renewal; smoke-test all supported Xray protocols.
- Harden privilege separation further. Upstream runs as root; privileged host jobs use fixed commands and a fixed request file; their API accepts only logged-in browser sessions.
- Signed, pinned remote release channel and explicit administrator approvals; migrate from 3X-UI including reverse proxy configurations; multi-provider DNS and firewall; safe rule pruning.
- Benchmark CPU, RAM, request latency, throughput and concurrency before making a performance claim. Advanced HWID monitoring remains deferred.
