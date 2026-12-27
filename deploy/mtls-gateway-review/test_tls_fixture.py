"""Actual in-memory TLS with disposable synthetic identities, no listener.
Not a proxy implementation or a substitute for testing nginx itself.
"""
from pathlib import Path
import tempfile
import ssl
import subprocess
import unittest
import shutil

HERE = Path(__file__).resolve().parent
HOST = "gateway.synthetic.invalid"


def openssl(*args, cwd):
    subprocess.run([shutil.which("openssl"), *args], cwd=cwd,
                   check=True, stdout=subprocess.DEVNULL,
                   stderr=subprocess.PIPE, timeout=15)


def ca(root, name):
    openssl("req", "-new", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
            "-subj", "/CN=Synthetic " + name,
            "-addext", "basicConstraints=critical,CA:TRUE,pathlen:0",
            "-addext", "keyUsage=critical,keyCertSign,cRLSign",
            "-keyout", name + ".key", "-out", name + ".pem", cwd=root)


def leaf(root, name, issuer, serial, *, server=False):
    openssl("req", "-new", "-newkey", "rsa:2048", "-nodes",
            "-subj", "/CN=Synthetic " + name, "-keyout", name + ".key",
            "-out", name + ".csr", cwd=root)
    ext = "basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\n"
    ext += "extendedKeyUsage=" + ("serverAuth\nsubjectAltName=DNS:" + HOST
                                 if server else "clientAuth") + "\n"
    (root / "leaf.ext").write_text(ext)
    openssl("x509", "-req", "-in", name + ".csr", "-CA", issuer + ".pem",
            "-CAkey", issuer + ".key", "-set_serial", str(serial), "-days", "1",
            "-extfile", "leaf.ext", "-out", name + ".pem", cwd=root)


def crl(root, revoked):
    # Synthetic index, one revoked serial. The validity needs only to cover
    # fixture execution; no system stores or real CA database ever touched.
    (root / "index.txt").write_text("")
    (root / "crlnumber").write_text("01\n")
    (root / "ca.cnf").write_text(
        "[ca]\ndefault_ca=issuer\n[issuer]\n"
        "database=index.txt\ncertificate=client-ca.pem\nprivate_key=client-ca.key\n"
        "default_md=sha256\ndefault_crl_days=1\ncrlnumber=crlnumber\n")
    if revoked:
        openssl("ca", "-config", "ca.cnf", "-revoke", "allowed.pem", cwd=root)
    openssl("ca", "-config", "ca.cnf", "-gencrl", "-out", "client.crl.pem", cwd=root)
    (root / "client-trust.pem").write_bytes(
        (root / "client-ca.pem").read_bytes() + (root / "client.crl.pem").read_bytes())


def handshake(root, identity=None, *, hostname=HOST, revoked=False, server_trust="server-ca", return_streams=False):
    crl(root, revoked)
    server_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    server_ctx.load_cert_chain(root / "server.pem", root / "server.key")
    server_ctx.load_verify_locations(cafile=root / "client-trust.pem")
    server_ctx.verify_mode = ssl.CERT_REQUIRED
    server_ctx.verify_flags |= ssl.VERIFY_CRL_CHECK_LEAF
    server_ctx.options |= ssl.OP_NO_TICKET
    client_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    client_ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    client_ctx.load_verify_locations(cafile=root / (server_trust + ".pem"))
    if identity:
        client_ctx.load_cert_chain(root / (identity + ".pem"), root / (identity + ".key"))
    ci, co, si, so = (ssl.MemoryBIO() for _ in range(4))
    client = client_ctx.wrap_bio(ci, co, server_hostname=hostname)
    server = server_ctx.wrap_bio(si, so, server_side=True)

    def transfer():
        si.write(co.read()) if co.pending else None
        ci.write(so.read()) if so.pending else None

    done_client = done_server = False
    for _ in range(100):
        if not done_client:
            try: client.do_handshake(); done_client = True
            except ssl.SSLWantReadError: pass
        transfer()
        if not done_server:
            try: server.do_handshake(); done_server = True
            except ssl.SSLWantReadError: pass
        transfer()
        if done_client and done_server:
            return (client,server,transfer) if return_streams else server.getpeercert()
    raise AssertionError("handshake did not terminate")


class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temp.name)
        for issuer in ("server-ca", "client-ca", "foreign-ca"):
            ca(cls.root, issuer)
        leaf(cls.root, "server", "server-ca", 1, server=True)
        leaf(cls.root, "allowed", "client-ca", 1)
        leaf(cls.root, "unlisted", "client-ca", 2)
        leaf(cls.root, "foreign", "foreign-ca", 1)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_allowed_and_same_ca_unlisted_serial(self):
        # TLS validates CA+EKU; the Nginx serial map is a further required gate,
        # not a feature supplied by Python handshake. Test peer serial facts.
        self.assertEqual(handshake(self.root, "allowed")["serialNumber"], "01")
        self.assertEqual(handshake(self.root, "unlisted")["serialNumber"], "02")

    def test_no_client_cert(self):
        with self.assertRaises(ssl.SSLError):
            handshake(self.root)

    def test_foreign_ca_same_serial(self):
        with self.assertRaises(ssl.SSLError):
            handshake(self.root, "foreign")

    def test_revoked_allowed_leaf(self):
        with self.assertRaises(ssl.SSLError):
            handshake(self.root, "allowed", revoked=True)

    def test_wrong_name_and_wrong_server_trust(self):
        for args in ({"hostname": "other.synthetic.invalid"}, {"server_trust": "foreign-ca"}):
            with self.assertRaises(ssl.SSLError):
                handshake(self.root, "allowed", **args)

    def test_existing_connection_survives_revocation_until_closed(self):
        client,server,transfer=handshake(self.root,"allowed",return_streams=True)
        # Replacing CRL for a new session does not retroactively revoke the
        # already authenticated TLS connection. Deliberately demonstrate this.
        with self.assertRaises(ssl.SSLError):
            handshake(self.root,"allowed",revoked=True)
        payload=b"synthetic already-established stream"
        client.write(payload);transfer()
        self.assertEqual(server.read(len(payload)),payload)
        # An operational response must close already-established connections;
        # this fixture has no sockets or actual proxy to stop.

    def test_old_signed_crl_could_undo_revocation_if_restored(self):
        crl(self.root,False)
        prior=self.root/"prior.crl.pem"
        prior.write_bytes((self.root/"client.crl.pem").read_bytes())
        crl(self.root,True)
        def verify(path):
            return subprocess.run([shutil.which("openssl"),"verify","-purpose","sslclient",
                "-CAfile","client-ca.pem","-CRLfile",path,"-crl_check","allowed.pem"],
                cwd=self.root,capture_output=True,timeout=10)
        self.assertNotEqual(verify("client.crl.pem").returncode,0)
        self.assertEqual(verify("prior.crl.pem").returncode,0)
        # Signature alone cannot detect rollback to an older still-valid CRL.
        # The future operator must keep a separate monotonic generation floor.

    def test_expiry_and_crl_signature_bounds(self):
        import time
        crl(self.root,False)
        openssl("crl","-in","client.crl.pem","-verify","-CAfile","client-ca.pem",
                "-noout",cwd=self.root)
        def run(*args):
            return subprocess.run([shutil.which("openssl"),*args],cwd=self.root,
                                  capture_output=True,timeout=10)
        self.assertNotEqual(run("crl","-in","client.crl.pem","-verify",
                               "-CAfile","foreign-ca.pem","-noout").returncode,0)
        # A signed certificate with insufficient remaining life is not a
        # suitable replacement. Actual server certificate lasts one day.
        self.assertEqual(run("x509","-in","server.pem","-checkend","900","-noout").returncode,0)
        self.assertNotEqual(run("x509","-in","server.pem","-checkend","172800","-noout").returncode,0)
        # Distinguish stale CRL from expired client leaf by using short CRL.
        openssl("ca","-config","ca.cnf","-gencrl","-crlhours","1",
                "-out","short.crl.pem",cwd=self.root)
        verify=["verify","-purpose","sslclient","-CAfile","client-ca.pem",
                "-CRLfile","short.crl.pem","-crl_check"]
        self.assertEqual(run(*verify,"allowed.pem").returncode,0)
        expired=run(*verify,"-attime",str(int(time.time())+7200),"allowed.pem")
        self.assertNotEqual(expired.returncode,0)
        self.assertIn(b"CRL has expired",expired.stderr)

    def test_static_review_contract(self):
        conf = (HERE / "nginx.review.conf.txt").read_text()
        self.assertEqual(conf.count("listen 127.0.0.1:18443 ssl"), 2)
        self.assertEqual(conf.count("proxy_pass "), 1)
        for rule in ("ssl_reject_handshake on;", "ssl_verify_client on;",
                     "ssl_crl /nonexistent/k01-source-only/client-ca.crl.pem;",
                     "map $ssl_client_serial $k01_device_ok",
                     '"01" 1;', "default 0;", "return 421;",
                     "if ($ssl_client_verify != SUCCESS) { return 403; }",
                     "if ($k01_device_ok = 0) { return 403; }",
                     "server unix:/nonexistent/k01-source-only/backend.sock;",
                     "proxy_set_header Authorization \"\";",
                     "proxy_cache off;", "proxy_next_upstream off;"):
            self.assertIn(rule, conf)
        for header in ("Authorization", "X-API-Key", "X-App-Token", "X-Auth-Token",
                       "Remote-User", "X-Remote-User", "X-Authenticated-User",
                       "X-Forwarded-User", "X-Auth-Request-User", "X-Auth-Request-Email"):
            self.assertIn(f'proxy_set_header {header} "";', conf)
        for prohibited in ("listen 0.0.0.0:", "listen [::]", "optional_no_ca",
                           "ssl_verify_client optional", "proxy_pass https://", "proxy_cookie_flags"):
            self.assertNotIn(prohibited, conf)
        # Source-only ordering check, not an nginx parser or integration test.
        self.assertLess(conf.index("if ($k01_device_ok = 0)"), conf.index("proxy_pass "))


if __name__ == "__main__":
    unittest.main()
