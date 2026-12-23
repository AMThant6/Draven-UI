#!/usr/bin/env bash
set -euo pipefail
# Certbot deploy hooks run only on a renewed certificate. Do not restart for
# other applications' certificates.
case "${RENEWED_LINEAGE:-}" in
    /etc/letsencrypt/live/draven-*) systemctl restart draven-ui.service ;;
esac
