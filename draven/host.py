#!/usr/bin/env python3
"""Draven-UI host manager. Root-only, fixed paths, narrowly allowlisted actions."""
import contextlib
import datetime as dt
import fcntl
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import socket
import sqlite3
import ssl
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
import urllib.error

ROOT = Path("/etc/x-ui/draven")
DB = Path("/etc/x-ui/x-ui.db")
APP = Path("/usr/local/x-ui")
HELPER = Path("/usr/local/lib/draven-ui/host.py")
SERVICE = "draven-ui.service"
DOMAIN_RE = re.compile(r"(?=.{4,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?\Z")
VERSION_RE = re.compile(r"\d+\.\d+\.\d+(?:-[a-zA-Z0-9.-]+)?\Z")
ZONE_RE = re.compile(r"[0-9a-fA-F]{32}\Z")
TOKEN_RE = re.compile(r"[a-zA-Z0-9_-]{20,200}\Z")
MAX_PACKAGE = 300 * 1024 * 1024

def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")

def run(*args, timeout=60, check=True):
    p = subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False, env={**os.environ,"LC_ALL":"C"})
    if check and p.returncode:
        # Avoid command-line arguments, stderr, and secrets in admin job records.
        raise RuntimeError(f"{Path(args[0]).name} failed (exit {p.returncode})")
    return p

def atomic(path, data, mode=0o600):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, tmp = tempfile.mkstemp(prefix=".draven-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            os.fchmod(f.fileno(), mode)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp)

def atomic_json(path, obj):
    atomic(path, json.dumps(obj, indent=2).encode())

def get_json(path, default=None):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return default

def settings():
    with sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=5) as conn:
        return dict(conn.execute("SELECT key,value FROM settings ORDER BY id"))

def write_settings(values):
    # Service must be stopped before this runs. Keys are fixed by caller.
    with sqlite3.connect(DB, timeout=10) as conn:
        for key,value in values.items():
            if conn.execute("UPDATE settings SET value=? WHERE key=?", (str(value),key)).rowcount == 0:
                conn.execute("INSERT INTO settings(key,value) VALUES (?,?)", (key,str(value)))

def backup():
    target = ROOT / "backups" / ("db-" + dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M%S-%f") + ".sqlite")
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    try:
        with sqlite3.connect(f"file:{DB}?mode=ro",uri=True,timeout=10) as source, sqlite3.connect(target) as dest:
            source.backup(dest)
            if dest.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise RuntimeError("Backup integrity check failed")
    except Exception:
        target.unlink(missing_ok=True)
        raise
    return target

def restore_db(snapshot):
    # Only run with panel stopped, so no WAL writer can race this replacement.
    for suffix in ("-wal","-shm"):
        Path(str(DB)+suffix).unlink(missing_ok=True)
    atomic(DB, snapshot.read_bytes())

def listening_ports(protocol):
    # One socket snapshot per transport, not one subprocess per inbound.
    result=run("ss", "-H", "-lnt" if protocol=="tcp" else "-lnu", check=False, timeout=5)
    if result.returncode: return set()
    ports=set()
    for line in result.stdout.splitlines():
        parts=line.split()
        if len(parts)>4:
            port=parts[3].rsplit(":",1)[-1]
            if port.isdigit(): ports.add(int(port))
    return ports

def public_inbound_rules():
    rules=set()
    sockets={transport:listening_ports(transport) for transport in ("tcp","udp")}
    with sqlite3.connect(f"file:{DB}?mode=ro",uri=True,timeout=5) as c:
        for port,protocol,listen,stream in c.execute("SELECT port,protocol,listen,stream_settings FROM inbounds WHERE enable=1 AND node_id IS NULL"):
            if not isinstance(port,int) or not 1<=port<=65535: continue
            if listen not in ("","0.0.0.0","::",None): continue
            if protocol in ("http","mixed","tunnel","tun"): continue  # Explicit admin exposure needed for these.
            try: network=json.loads(stream or "{}").get("network","tcp")
            except (ValueError,AttributeError): continue
            transports = ("udp",) if protocol in ("wireguard","hysteria","tuic","amneziawg","masque") or network in ("kcp","quic","hysteria") else ("tcp", "udp") if protocol=="shadowsocks" else ("tcp",)
            for transport in transports:
                if port in sockets[transport]:
                    rules.add(f"{port}/{transport}")
    return sorted(rules,key=lambda r:(int(r.split('/')[0]),r))

def ufw_status():
    if not shutil.which("ufw"): return "Not installed"
    r=run("ufw","status",check=False,timeout=5)
    if r.returncode: return "Unavailable"
    return "Active" if "Status: active" in r.stdout else "Inactive"

def firewall():
    if ufw_status() != "Active":
        raise RuntimeError("UFW is not active; no rules changed. Enable it safely at installation or manage your existing firewall.")
    rules=public_inbound_rules()
    st=settings()
    if st.get("webListen") not in ("127.0.0.1","::1"):
        rules.append(f"{int(st.get('webPort','8443'))}/tcp")
    if st.get("subEnable","true")=="true" and st.get("subListen") not in ("127.0.0.1","::1"):
        rules.append(f"{int(st.get('subPort','2096'))}/tcp")
    current=run("ufw","status",timeout=5).stdout
    # Do not invoke ufw for obvious existing unrestricted allows.
    present=set()
    for line in current.splitlines():
        match=re.match(r"^(\d+/(?:tcp|udp))\s+ALLOW(?: IN)?\s+Anywhere\s*$",line)
        if match: present.add(match.group(1))
    for rule in sorted(set(rules)-present):
        run("ufw","allow",rule,"comment","Draven-UI",timeout=20)
    return f"Synchronized {len(set(rules))} configured rules. Existing rules preserved."

def api_cf(method, path, token, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req=urllib.request.Request("https://api.cloudflare.com/client/v4/"+path, data=data, method=method,
        headers={"Authorization":"Bearer "+token,"Content-Type":"application/json"})
    try:
        with urllib.request.urlopen(req,timeout=20) as r:
            result=json.loads(r.read(1000000))
        if not result.get("success"):
            raise RuntimeError("Cloudflare API rejected the request")
        return result.get("result")
    except (urllib.error.URLError, ValueError):
        raise RuntimeError("Cloudflare API request failed") from None

def validate_domain(j):
    domain=j.get("domain","").lower()
    email=j.get("email","")
    token=j.get("token","")
    zone=j.get("zone","")
    ip=j.get("ipv4","")
    if not DOMAIN_RE.fullmatch(domain): raise ValueError("Invalid domain name")
    if len(email)>254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",email) or email.startswith("-"): raise ValueError("Invalid email address")
    if not TOKEN_RE.fullmatch(token): raise ValueError("Invalid Cloudflare API token")
    if bool(zone)!=bool(ip): raise ValueError("Provide both zone ID and IPv4 or neither")
    if zone:
        if not ZONE_RE.fullmatch(zone): raise ValueError("Invalid Cloudflare zone ID")
        if not ipaddress.IPv4Address(ip).is_global: raise ValueError("Public IPv4 required")
    return domain,email,token,zone,ip

def certificate_health(path):
    if not path: return "Not configured"
    r=run("openssl","x509","-in",path,"-noout","-enddate",check=False,timeout=5)
    return r.stdout.strip().removeprefix("notAfter=") if r.returncode==0 else "Unavailable"

def wait_healthy(st, verify_tls=False):
    """A real HTTP login-page response and (if enabled) verified TLS handshake."""
    port=int(st.get("webPort","8443"))
    base=st.get("webBasePath","/")
    host=st.get("webDomain") or "localhost"
    # Connect locally with correct SNI and Host; do not depend on public DNS propagation.
    tls=bool(st.get("webCertFile") and st.get("webKeyFile"))
    deadline=time.monotonic()+45
    while time.monotonic()<deadline:
        try:
            with socket.create_connection(("127.0.0.1",port),timeout=3) as raw:
                sock=raw
                if tls:
                    ctx=ssl.create_default_context() if verify_tls else ssl._create_unverified_context()
                    sock=ctx.wrap_socket(raw,server_hostname=host)
                with contextlib.closing(sock):
                    sock.sendall(f"GET {base} HTTP/1.1\r\nHost: {host}:{port}\r\nConnection: close\r\n\r\n".encode())
                    line=sock.recv(4096).split(b"\r\n",1)[0]
                    if re.match(rb"HTTP/1\.[01] (200|30[1278]) ",line):
                        if st.get("subEnable","true")=="true":
                            with socket.create_connection(("127.0.0.1",int(st.get("subPort","2096"))),timeout=3) as sub:
                                if st.get("subCertFile"):
                                    ctx=ssl.create_default_context() if verify_tls else ssl._create_unverified_context()
                                    with ctx.wrap_socket(sub,server_hostname=st.get("subDomain") or host): pass
                        if run("systemctl","is-active",SERVICE,check=False).returncode==0: return
        except (OSError,ValueError): pass
        time.sleep(1)
    raise RuntimeError("Panel/subscription health check failed")

def issue_domain(j):
    domain,email,token,zone,ip=validate_domain(j)
    st=settings()
    if st.get("webPort","8443")!="8443" or st.get("subPort","2096")!="2096":
        raise RuntimeError("Managed domain setup requires panel 8443 and subscription 2096")
    if ufw_status()!="Active":
        raise RuntimeError("Activate UFW safely before exposing management and subscription ports")
    if zone:
        # Never replace an existing record or switch off a proxy implicitly.
        records=api_cf("GET",f"zones/{zone}/dns_records?type=A&name={domain}",token)
        if not records:
            api_cf("POST",f"zones/{zone}/dns_records",token,{"type":"A","name":domain,"content":ip,"ttl":300,"proxied":False})
        elif any(r.get("content")!=ip or r.get("proxied") for r in records):
            raise RuntimeError("Existing DNS records differ or are proxied; edit them manually")
    # Ensure DNS resolves before attempting to provision.
    try:
        addresses={r[4][0] for r in socket.getaddrinfo(domain,None,type=socket.SOCK_STREAM)}
    except socket.gaierror:
        raise RuntimeError("Domain does not resolve yet; wait for DNS propagation and retry") from None
    if ip and ip not in addresses: raise RuntimeError("DNS has not propagated to this server yet; retry shortly")
    credentials=ROOT / f"cloudflare-{domain}.ini"
    previous=credentials.read_bytes() if credentials.exists() else None
    atomic(credentials, f"dns_cloudflare_api_token = {token}\n".encode())
    try:
        run("certbot","certonly","--non-interactive","--agree-tos","--email",email,
            "--dns-cloudflare","--dns-cloudflare-credentials",str(credentials),
            "--dns-cloudflare-propagation-seconds","60","--cert-name",f"draven-{domain}",
            "-d",domain,"--keep-until-expiring",timeout=600)
    except Exception:
        if previous is None: credentials.unlink(missing_ok=True)
        else: atomic(credentials,previous)
        raise
    live=Path("/etc/letsencrypt/live")/f"draven-{domain}"
    cert,key=live/"fullchain.pem",live/"privkey.pem"
    verify=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); verify.load_cert_chain(cert,key)
    # With a valid certificate already available, make the management services accessible.
    snapshot=backup()
    new={"webListen":"0.0.0.0","webDomain":domain,"webCertFile":str(cert),"webKeyFile":str(key),
         "subListen":"0.0.0.0","subDomain":domain,"subCertFile":str(cert),"subKeyFile":str(key),"subEnable":"true","subURI":""}
    # UFW allows only needed listeners; port 443 remains reserved for a real VPN inbound.
    run("ufw","allow","8443/tcp","comment","Draven-UI HTTPS")
    run("ufw","allow","2096/tcp","comment","Draven-UI subscriptions")
    run("systemctl","stop",SERVICE)
    # Take a final snapshot while quiescent so rollback retains latest changes.
    try:
        snapshot=backup()
    except Exception:
        run("systemctl","start",SERVICE)
        raise
    try:
        write_settings(new)
        run("systemctl","start",SERVICE)
        wait_healthy({**st,**new},verify_tls=True)
    except Exception:
        run("systemctl","stop",SERVICE,check=False)
        restore_db(snapshot)
        run("systemctl","start",SERVICE)
        raise RuntimeError("TLS activation failed; previous database and panel settings restored") from None
    atomic_json(ROOT/"domain.json",{"domain":domain,"configured":now()})
    return f"Certificate activated. Reconnect at https://{domain}:8443{st.get('webBasePath','/')}"

def digest(path):
    with path.open("rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()

def safe_package(path, dest):
    """Only known regular files; no links, devices, traversal or arbitrary scripts."""
    allowed={"x-ui/x-ui","x-ui/bin/xray-linux-amd64","x-ui/bin/xray-linux-arm64","x-ui/bin/geoip.dat","x-ui/bin/geosite.dat","x-ui/draven-version","x-ui/host.py"}
    total=0
    seen=set()
    with tarfile.open(path,"r:gz") as tf:
        for item in tf:
            name=item.name.removeprefix("./")
            if item.isdir() and name in ("x-ui","x-ui/bin"): continue
            if name not in allowed or not item.isfile() or name in seen: raise ValueError("Invalid release archive member")
            seen.add(name); total+=item.size
            if total>MAX_PACKAGE: raise ValueError("Release expands beyond limit")
            out=dest/name
            out.parent.mkdir(parents=True,exist_ok=True)
            with tf.extractfile(item) as src, out.open("wb") as f: shutil.copyfileobj(src,f)
            out.chmod(0o755 if name.endswith("/x-ui") or "/xray-" in name else 0o644)
    if not {"x-ui/x-ui","x-ui/draven-version","x-ui/host.py"}.issubset(seen): raise ValueError("Missing required release files")
    v=(dest/"x-ui/draven-version").read_text().strip()
    if not VERSION_RE.fullmatch(v): raise ValueError("Invalid release version")
    return v

def version():
    return (APP/"draven-version").read_text().strip()

def stage(source, expected):
    if not re.fullmatch(r"[a-fA-F0-9]{64}",expected): raise ValueError("Expected SHA-256 must be 64 hexadecimal characters")
    p=Path(source)
    if p.stat().st_size>MAX_PACKAGE: raise ValueError("Release package too large")
    staged=ROOT/"staged.tar.gz"
    with tempfile.TemporaryDirectory(dir=ROOT) as td:
        private=Path(td)/"release.tar.gz"; shutil.copyfile(p,private)
        if digest(private)!=expected.lower(): raise ValueError("SHA-256 mismatch; package rejected")
        v=safe_package(private,Path(td)/"contents")
        if tuple(map(int,v.split("-")[0].split("."))) <= tuple(map(int,version().split("-")[0].split("."))):
            raise ValueError("Release version must be newer than the installed version")
        os.replace(private,staged); staged.chmod(0o600)
        atomic_json(ROOT/"staged.json",{"version":v,"sha256":expected.lower()})
    return f"Verified and staged {v}"

def update():
    staged=ROOT/"staged.tar.gz"; meta=get_json(ROOT/"staged.json",{})
    if not staged.is_file() or digest(staged)!=meta.get("sha256"): raise ValueError("No verified staged release")
    with tempfile.TemporaryDirectory(dir=ROOT) as td:
        v=safe_package(staged,Path(td))
        if v!=meta.get("version"): raise ValueError("Staged version mismatch")
        src=Path(td)/"x-ui"
        st=settings()
        old=ROOT/"previous"
        if old.exists(): shutil.rmtree(old)
        old.mkdir(mode=0o700)
        # Keep runtime config and source-of-truth DB separately from release files.
        candidates=[p for p in src.rglob("*") if p.is_file() and p.name!="host.py"]
        run("systemctl","stop",SERVICE)
        try:
            snap=backup()
        except Exception:
            run("systemctl","start",SERVICE)
            raise
        try:
            shutil.copy2(HELPER,old/"host.py")
            # Finish backing up every affected file before touching any of them.
            for p in candidates:
                rel=p.relative_to(src); dest=APP/rel
                if dest.exists():
                    o=old/rel; o.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(dest,o)
        except Exception:
            run("systemctl","start",SERVICE)
            raise
        changed=[]
        try:
            for p in candidates:
                rel=p.relative_to(src); dest=APP/rel
                dest.parent.mkdir(parents=True,exist_ok=True)
                changed.append(rel)
                atomic(dest,p.read_bytes(),0o755 if os.access(p,os.X_OK) else 0o644)
            # Update helper only after new panel passes health check.
            run("systemctl","start",SERVICE)
            wait_healthy(st,verify_tls=bool(st.get("webDomain")))
            atomic(HELPER,(src/"host.py").read_bytes(),0o755)
        except Exception:
            run("systemctl","stop",SERVICE,check=False)
            for rel in changed:
                dest=APP/rel; prior=old/rel
                if prior.is_file(): atomic(dest,prior.read_bytes(),prior.stat().st_mode & 0o777)
                else: dest.unlink(missing_ok=True)
            if (old/"host.py").is_file(): atomic(HELPER,(old/"host.py").read_bytes(),0o755)
            restore_db(snap)
            run("systemctl","start",SERVICE)
            wait_healthy(st,verify_tls=bool(st.get("webDomain")))
            raise RuntimeError("Update health check failed; previous version restored") from None
    staged.unlink(missing_ok=True); (ROOT/"staged.json").unlink(missing_ok=True)
    return f"Draven-UI {v} installed and health checked."

def status():
    if not ROOT.joinpath("installed").exists(): return {"managed":False}
    st=settings()
    job=get_json(ROOT/"job.json",{})
    if ROOT.joinpath("request.json").exists(): job={"state":"queued","action":"Host operation","message":"Waiting for host service","updated":now()}
    if job.get("state")=="running" and (time.time()-ROOT.joinpath("job.json").stat().st_mtime)>900:
        job={"state":"failed","action":job.get("action","Operation"),"message":"Job interrupted or timed out. Check journalctl -u draven-host-job.","updated":now()}
    return {"managed":True,"version":version(),"domain":st.get("webDomain",""),
            "certificate":certificate_health(st.get("webCertFile")),"panel":"Running",
            "subscription":st.get("subPort","2096"),"firewall":ufw_status(),
            "automaticFirewall":ROOT.joinpath("auto-firewall").exists(),"rules":public_inbound_rules(),
            "staged":get_json(ROOT/"staged.json",{}).get("version",""),
            "backups":[p.name for p in sorted((ROOT/"backups").glob("*.sqlite"),reverse=True)[:8]],"job":job or None}

def main():
    if os.geteuid()!=0: raise PermissionError("Root access is required")
    command=sys.argv[1] if len(sys.argv)>1 else "status"
    if command=="status":
        print(json.dumps(status())); return
    ROOT.mkdir(mode=0o700,parents=True,exist_ok=True)
    with (ROOT/"lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        if command=="stage" and len(sys.argv)==4:
            print(stage(sys.argv[2],sys.argv[3]));return
        if command=="sync":
            if ROOT.joinpath("auto-firewall").exists() and ufw_status()=="Active": print(firewall())
            return
        if command=="backup":
            print(backup());return
        if command!="job": raise ValueError("Unrecognized host command")
        request=ROOT/"request.json"
        try:
            j=json.loads(request.read_text())
        finally:
            request.unlink(missing_ok=True)
        action=j.get("action")
        atomic_json(ROOT/"job.json",{"state":"running","action":action,"message":"Operation running","updated":now()})
        try:
            result={"domain":lambda:issue_domain(j),"firewall":firewall,"backup":lambda:f"Backup created: {backup().name}","update":update}[action]()
            state="success"
        except (ValueError,RuntimeError,TimeoutError,subprocess.TimeoutExpired,OSError,sqlite3.Error) as e:
            # Known errors contain only fixed messages or non-secret path information.
            result=str(e) if isinstance(e,(ValueError,RuntimeError)) else f"Operation failed ({type(e).__name__}); see server logs."
            state="failed"
        except Exception:
            state="failed";result="Operation failed unexpectedly; check the server journal."
        atomic_json(ROOT/"job.json",{"state":state,"action":action,"message":result,"updated":now()})

if __name__=="__main__":
    main()
