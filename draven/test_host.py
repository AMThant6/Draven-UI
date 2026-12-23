import hashlib
import io
import json
from pathlib import Path
import sqlite3
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import host

class HostTests(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory()
        self.root=Path(self.t.name)
        self.db=self.root/"x-ui.db"
        self.patchers=[patch.object(host,"ROOT",self.root/"state"),patch.object(host,"DB",self.db),patch.object(host,"APP",self.root/"app")]
        for p in self.patchers: p.start()
        host.ROOT.mkdir()
        host.APP.mkdir()
        (host.APP/"draven-version").write_text("0.1.0")
        with sqlite3.connect(self.db) as db:
            db.executescript("CREATE TABLE settings(id INTEGER PRIMARY KEY, key TEXT, value TEXT); CREATE TABLE inbounds(port INTEGER, protocol TEXT, listen TEXT, stream_settings TEXT, enable INTEGER, node_id INTEGER);")
            db.execute("INSERT INTO settings(key,value) VALUES('webPort','8443')")
    def tearDown(self):
        for p in reversed(self.patchers): p.stop()
        self.t.cleanup()
    def package(self, version="0.2.0", extra=None):
        path=self.root/"release.tar.gz"
        with tarfile.open(path,"w:gz") as t:
            for name,content in {"x-ui/x-ui":b"binary","x-ui/host.py":b"helper","x-ui/draven-version":version.encode(),**(extra or {})}.items():
                item=tarfile.TarInfo(name);item.size=len(content);t.addfile(item,io.BytesIO(content))
        return path
    def test_domain_validation(self):
        j=dict(domain="vpn.example.org",email="admin@example.org",token="a"*32,zone="b"*32,ipv4="8.8.8.8")
        self.assertEqual(host.validate_domain(j)[0],"vpn.example.org")
        for changes in [{"domain":"example.org;rm"},{"ipv4":"192.168.1.1"},{"zone":"../bad"},{"token":"token\nfoo=bar"},{"email":"--foo"}]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                host.validate_domain({**j,**changes})
    def test_backup_and_restore(self):
        b=host.backup()
        self.assertEqual(b.stat().st_mode&0o777,0o600)
        host.write_settings({"webPort":"2096","new":"value"})
        self.assertEqual(host.settings()["webPort"],"2096")
        host.restore_db(b)
        self.assertEqual(host.settings(),{"webPort":"8443"})
    def test_stage_good_bad_hash_and_downgrade(self):
        a=self.package()
        with self.assertRaisesRegex(ValueError,"mismatch"): host.stage(str(a),"0"*64)
        self.assertIn("0.2.0",host.stage(str(a),host.digest(a)))
        self.assertEqual(host.get_json(host.ROOT/"staged.json")["version"],"0.2.0")
        a=self.package("0.0.9")
        with self.assertRaisesRegex(ValueError,"newer"): host.stage(str(a),host.digest(a))
    def test_reject_traversal_unexpected_member(self):
        a=self.package(extra={"x-ui/../../evil":b"bad"})
        with self.assertRaisesRegex(ValueError,"Invalid release"): host.safe_package(a,self.root/"extract")
        self.assertFalse((self.root/"evil").exists())
    def test_firewall_only_local_enabled_bound_inbound(self):
        with sqlite3.connect(self.db) as db:
            db.executemany("INSERT INTO inbounds VALUES(?,?,?,?,?,?)",[
                (443,"vless","",json.dumps({"network":"tcp"}),1,None),
                (2053,"vless","127.0.0.1","{}",1,None),
                (9900,"vless","","{}",0,None),
                (444,"vless","","{}",1,2),
                (8080,"http","","{}",1,None),
                (8444,"hysteria","","{}",1,None),
                (555,"vless","","{}",1,None)])
        with patch.object(host,"listening_ports",side_effect=lambda transport: {443,2053,9900,444,8080} if transport=="tcp" else {8444}):
            self.assertEqual(host.public_inbound_rules(),["443/tcp","8444/udp"])
    def test_update_rolls_back_files_and_database(self):
        (host.APP/"x-ui").write_bytes(b"old-panel")
        helper=self.root/"host.py"
        helper.write_bytes(b"old-helper")
        a=self.package()
        host.stage(str(a),host.digest(a))
        with patch.object(host,"HELPER",helper), patch.object(host,"run"), patch.object(host,"wait_healthy",side_effect=[RuntimeError("bad"),None]):
            with self.assertRaisesRegex(RuntimeError,"restored"):
                host.update()
        self.assertEqual(host.version(),"0.1.0")
        self.assertEqual((host.APP/"x-ui").read_bytes(),b"old-panel")
        self.assertEqual(helper.read_bytes(),b"old-helper")
        self.assertEqual(host.settings()["webPort"],"8443")
    def test_update_success(self):
        (host.APP/"x-ui").write_bytes(b"old-panel")
        helper=self.root/"host.py"
        helper.write_bytes(b"old-helper")
        a=self.package()
        host.stage(str(a),host.digest(a))
        with patch.object(host,"HELPER",helper), patch.object(host,"run"), patch.object(host,"wait_healthy"):
            self.assertIn("0.2.0",host.update())
        self.assertEqual(host.version(),"0.2.0")
        self.assertEqual((host.APP/"x-ui").read_bytes(),b"binary")
        self.assertEqual(helper.read_bytes(),b"helper")
        self.assertFalse((host.ROOT/"staged.tar.gz").exists())
    def test_inactive_firewall_refuses(self):
        with patch.object(host,"ufw_status",return_value="Inactive"), self.assertRaisesRegex(RuntimeError,"not active"):
            host.firewall()

if __name__=="__main__":unittest.main()
