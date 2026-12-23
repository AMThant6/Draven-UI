import importlib.util
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import host

spec = importlib.util.spec_from_file_location("public_access", Path(__file__).with_name("enable-public-access.py"))
public = importlib.util.module_from_spec(spec)
spec.loader.exec_module(public)


class PublicAccessTests(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        root = Path(self.t.name)
        for name, value in {"ROOT": root/"state", "DB": root/"x-ui.db", "APP": root/"app"}.items():
            p = patch.object(host, name, value)
            p.start()
            self.addCleanup(p.stop)
        host.ROOT.mkdir()
        host.APP.mkdir()
        (host.ROOT/"installed").touch()
        (host.APP/"draven-version").write_text("0.1.0")
        with sqlite3.connect(host.DB) as db:
            db.executescript("CREATE TABLE settings(id INTEGER PRIMARY KEY,key TEXT,value TEXT);CREATE TABLE users(id INTEGER PRIMARY KEY,username TEXT,login_epoch INTEGER);INSERT INTO users VALUES(1,'admin',1)")
        host.write_settings({"webListen":"127.0.0.1","webDomain":"","webPort":"8443","webBasePath":"/test/",
                             "webCertFile":str(host.ROOT/"bootstrap.crt"),"webKeyFile":str(host.ROOT/"bootstrap.key"),"subListen":"127.0.0.1"})
        self.initial = host.settings()
        self.commands = []
        self.rotates = True

    def fake_run(self, *args, **kw):
        self.commands.append(args)
        if args[0] == "openssl" and args[1] == "req":
            Path(args[args.index("-keyout")+1]).write_text("key")
            Path(args[args.index("-out")+1]).write_text("cert")
        if args[0] == str(host.APP/"x-ui"):
            if self.rotates:
                with sqlite3.connect(host.DB) as db:
                    db.execute("UPDATE users SET login_epoch=login_epoch+1")
                return subprocess.CompletedProcess(args,0,"Username and password updated successfully","")
        return subprocess.CompletedProcess(args,0,"","")

    def test_success(self):
        with patch.object(host,"run",side_effect=self.fake_run), patch.object(host,"ufw_status",return_value="Active"), patch.object(host,"wait_healthy"):
            username,password,url,fingerprint = public.convert(host,"8.8.8.8")
        self.assertEqual(username,"admin")
        self.assertEqual(len(password),48)
        self.assertEqual(url,"https://8.8.8.8:8443/test/")
        self.assertEqual(host.settings()["webListen"],"0.0.0.0")
        self.assertEqual(host.settings()["subListen"],"127.0.0.1")
        self.assertTrue(any(c[:3]==("ufw","allow","8443/tcp") for c in self.commands))

    def test_rotation_failure_does_not_expose(self):
        self.rotates = False
        with patch.object(host,"run",side_effect=self.fake_run), patch.object(host,"ufw_status",return_value="Active"), patch.object(host,"wait_healthy"):
            with self.assertRaisesRegex(RuntimeError,"password rotation"):
                public.convert(host,"8.8.8.8")
        self.assertEqual(host.settings(),self.initial)
        self.assertFalse(any(c[0]=="ufw" for c in self.commands))

    def test_health_failure_restores_private_listener(self):
        with patch.object(host,"run",side_effect=self.fake_run), patch.object(host,"ufw_status",return_value="Active"), patch.object(host,"wait_healthy",side_effect=RuntimeError("test")):
            with self.assertRaisesRegex(RuntimeError,"test"):
                public.convert(host,"8.8.8.8")
        self.assertEqual(host.settings(),self.initial)
        self.assertFalse(any(c[0]=="ufw" for c in self.commands))
        with sqlite3.connect(host.DB) as db:
            self.assertEqual(db.execute("SELECT login_epoch FROM users").fetchone()[0],1)

    def test_reject_private_address(self):
        for ip in ["127.0.0.1","10.0.0.1","224.0.0.1","invalid"]:
            with self.assertRaises(public.argparse.ArgumentTypeError):
                public.public_ipv4(ip)


if __name__ == "__main__":
    unittest.main()
