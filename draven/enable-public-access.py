#!/usr/bin/env python3
"""One-time conversion of an existing local-only Draven 0.1.0 test installation."""
import argparse
import fcntl
import importlib.util
import ipaddress
import os
import secrets
import shutil
import sqlite3
import tempfile
from pathlib import Path


def public_ipv4(value):
    try:
        ip = ipaddress.IPv4Address(value)
    except ValueError:
        raise argparse.ArgumentTypeError("A public IPv4 address is required.") from None
    if not ip.is_global or ip.is_multicast or ip.is_reserved:
        raise argparse.ArgumentTypeError("A public IPv4 address is required.")
    return str(ip)


def convert(m, ip):
    """Caller holds the installed host manager lock. Never modify domain installations."""
    st = m.settings()
    if (m.version() != "0.1.0" or not (m.ROOT / "installed").is_file()
            or st.get("webListen") != "127.0.0.1" or st.get("webPort") != "8443"
            or st.get("webDomain") or st.get("webCertFile") != str(m.ROOT / "bootstrap.crt")
            or st.get("webKeyFile") != str(m.ROOT / "bootstrap.key")
            or st.get("subListen") != "127.0.0.1"):
        raise RuntimeError("Expected an original local-only Draven 0.1.0 installation; no changes made.")
    if m.ufw_status() != "Active":
        raise RuntimeError("UFW must already be active. No changes made.")
    certdir = Path(tempfile.mkdtemp(prefix="public-bootstrap-", dir=m.ROOT))
    cert, key = certdir / "panel.crt", certdir / "panel.key"
    password = secrets.token_hex(24)
    snapshot = None
    stopped = False
    try:
        m.run("openssl", "req", "-x509", "-newkey", "rsa:3072", "-nodes", "-days", "14",
              "-subj", "/CN=" + ip, "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1,IP:" + ip,
              "-keyout", str(key), "-out", str(cert), timeout=60)
        key.chmod(0o600)
        m.run("systemctl", "stop", m.SERVICE)
        stopped = True
        snapshot = m.backup()
        with sqlite3.connect(m.DB) as db:
            users = db.execute("SELECT username, login_epoch FROM users ORDER BY id").fetchall()
        if len(users) != 1:
            raise RuntimeError("Expected exactly one existing administrator; no changes made.")
        username, old_epoch = users[0]
        result = m.run(str(m.APP / "x-ui"), "setting", "-username", username, "-password", password)
        # The CLI can return zero even if the user update fails. Check its success
        # message and the durable login epoch, before changing any listener.
        with sqlite3.connect(m.DB) as db:
            current = db.execute("SELECT username, login_epoch FROM users ORDER BY id").fetchall()
        if "Username and password updated successfully" not in result.stdout or current != [(username, (old_epoch or 0) + 1)]:
            raise RuntimeError("Could not verify administrator password rotation.")
        m.write_settings({"webListen": "0.0.0.0", "webCertFile": str(cert), "webKeyFile": str(key)})
        m.run("systemctl", "start", m.SERVICE)
        m.wait_healthy(m.settings())
        fingerprint = m.run("openssl", "x509", "-in", str(cert), "-noout", "-sha256", "-fingerprint").stdout.strip()
        m.run("ufw", "allow", "8443/tcp", "comment", "Draven-UI HTTPS")
    except BaseException:
        # Restore the previous private listener and credentials on any failure.
        if stopped:
            if snapshot is not None:
                m.run("systemctl", "stop", m.SERVICE)
                m.restore_db(snapshot)
            m.run("systemctl", "start", m.SERVICE)
        shutil.rmtree(certdir, ignore_errors=True)
        raise
    return username, password, f"https://{ip}:8443{st['webBasePath']}", fingerprint


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--public-ip", type=public_ipv4, required=True)
    args = parser.parse_args()
    if os.geteuid() != 0:
        parser.error("Run with sudo on the Draven test server.")
    os.umask(0o077)
    spec = importlib.util.spec_from_file_location("host", "/usr/local/lib/draven-ui/host.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    with (m.ROOT / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        username, password, url, fingerprint = convert(m, args.public_ip)
    print("Public dashboard enabled.")
    print("Dashboard URL:", url)
    print("Username:", username)
    print("NEW password:", password)
    print("Verify the temporary self-signed certificate fingerprint before login:", fingerprint)
    print("Change credentials and configure trusted Domain & TLS in the dashboard.")
    print("Provider firewall must also allow TCP 8443. VPN and subscription settings are unchanged.")


if __name__ == "__main__":
    main()
