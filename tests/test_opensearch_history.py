"""Offline regressions; requires helm, openssl and PyYAML. Never contacts Kubernetes."""
from pathlib import Path
import subprocess
import tempfile
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]


def render(values):
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "values.yaml"
        path.write_text(yaml.safe_dump(values))
        result = subprocess.run(
            ["helm", "template", "fred-stack", str(ROOT / "k3d"),
             "--namespace", "fred-infra", "-f", str(path)],
            capture_output=True, text=True, check=True,
        )
        return {(d["kind"], d["metadata"].get("namespace", "fred-infra"),
                 d["metadata"]["name"]): d
                for d in yaml.safe_load_all(result.stdout) if d}


class HistoryManifests(unittest.TestCase):
    def test_workstation_trust_uses_configmaps_not_host_file_mounts(self):
        manifests = render({"nodeCaBundle": "PUBLIC-WORKSTATION-CA\n"})
        for namespace in ("fred-weaver", "fred-swift"):
            self.assertEqual(manifests["ConfigMap", namespace, "node-ca"]["data"],
                             {"ca-certificates.crt": "PUBLIC-WORKSTATION-CA\n"})
        values = yaml.safe_load((ROOT / "k3d-apps/fred/values-weaver.yaml").read_text())
        for name in ("control-plane-backend", "fred-agents",
                     "knowledge-flow-backend", "knowledge-flow-worker"):
            app = values["applications"][name]
            volume = next(v for v in app["extraVolumes"] if v["name"] == "node-ca")
            self.assertEqual(volume, {"name": "node-ca", "configMap": {"name": "node-ca"}})
            mount = next(v for v in app["extraVolumeMounts"] if v["name"] == "node-ca")
            self.assertEqual(mount, {"name": "node-ca", "mountPath": "/etc/fred/node-ca",
                                     "readOnly": True})

    def test_make_reuses_operator_tls_before_explicit_overrides(self):
        with tempfile.TemporaryDirectory() as directory:
            retained = Path(directory) / "http-tls.values.yaml"
            retained.write_text("opensearch: {}\n")
            extra = Path(directory) / "extra.yaml"
            extra.write_text("opensearch: {}\n")
            for target, command in (("k3d-up", "sync"), ("k3d-validate", "template")):
                with self.subTest(target=target):
                    result = subprocess.run(
                        ["make", "--no-print-directory", "-n", target,
                         "--eval", f"override K3D_TLS_VALUES := $(wildcard {retained})",
                         f"VALUES={extra}"], cwd=ROOT, capture_output=True, text=True, check=True)
                    self.assertIn(f"helmfile {command} --values {retained} --values {extra}", result.stdout)
                    if target == "k3d-validate":
                        self.assertIn(f"helm lint k3d --values {retained} --values {extra}", result.stdout)
            retained.unlink()
            result = subprocess.run(
                ["make", "--no-print-directory", "-n", "k3d-validate",
                 "--eval", f"override K3D_TLS_VALUES := $(wildcard {retained})"],
                cwd=ROOT, capture_output=True, text=True, check=True)
            self.assertIn("helmfile template  >/dev/null", result.stdout)
            self.assertNotIn("--values", result.stdout)

    def test_http_only_identity_and_public_trust(self):
        values = {"opensearch": {"httpTls": {
            "existingSecret": "http-version-1", "caBundle": "PUBLIC-CA"}}}
        manifests = render(values)
        deployment = manifests["Deployment", "fred-infra", "opensearch"]
        self.assertEqual(deployment["spec"]["strategy"]["type"], "Recreate")
        self.assertIsNone(deployment["spec"]["strategy"]["rollingUpdate"])
        pod = deployment["spec"]["template"]["spec"]
        server = pod["containers"][0]
        tls_args = [arg for arg in server["args"] if "plugins.security" in arg]
        self.assertEqual(tls_args, [
            "-Eplugins.security.ssl.http.pemcert_filepath=http-tls/tls.crt",
            "-Eplugins.security.ssl.http.pemkey_filepath=http-tls/tls.key",
        ])
        env = {item["name"]: item for item in server["env"]}
        self.assertEqual(env["DISABLE_INSTALL_DEMO_CONFIG"]["value"], "false")
        volumes = {item["name"]: item for item in pod["volumes"]}
        self.assertEqual(volumes["opensearch-data"]["persistentVolumeClaim"]["claimName"],
                         "opensearch-data")
        self.assertEqual(volumes["opensearch-http-tls"]["secret"]["secretName"],
                         "http-version-1")
        for ns in ("fred-infra", "fred-weaver"):
            self.assertEqual(manifests["ConfigMap", ns, "opensearch-http-ca"]["data"],
                             {"ca.crt": "PUBLIC-CA"})
        self.assertNotIn(("ConfigMap", "fred-swift", "opensearch-http-ca"), manifests)
        for name in ("opensearch-identities", "opensearch-post-install"):
            job = manifests["Job", "fred-infra", name]
            script = job["spec"]["template"]["spec"]["containers"][0]["command"][-1]
            self.assertIn("--cacert /etc/opensearch-ca/ca.crt", script)
            self.assertNotIn("-k ", script)
        # Certificate generation is external: two offline renders keep the pod identical.
        self.assertEqual(deployment, render(values)["Deployment", "fred-infra", "opensearch"])

    def test_default_does_not_switch_the_shared_certificate(self):
        manifests = render({})
        server = manifests["Deployment", "fred-infra", "opensearch"][
            "spec"]["template"]["spec"]["containers"][0]
        self.assertFalse(any("ssl.http.pem" in arg for arg in server["args"]))
        self.assertNotIn(("ConfigMap", "fred-weaver", "opensearch-http-ca"), manifests)


class CertificateVerification(unittest.TestCase):
    def test_correct_ca_wrong_ca_wrong_name(self):
        with tempfile.TemporaryDirectory() as directory:
            def openssl(*args, success=True):
                result = subprocess.run(["openssl", *args], cwd=directory,
                                        capture_output=True, text=True)
                if success:
                    self.assertEqual(result.returncode, 0, result.stderr)
                else:
                    self.assertNotEqual(result.returncode, 0)
                return result

            for name in ("ca", "wrong-ca"):
                openssl("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                        "-keyout", name + ".key", "-out", name + ".crt",
                        "-subj", "/CN=" + name,
                        "-addext", "basicConstraints=critical,CA:TRUE",
                        "-addext", "keyUsage=critical,keyCertSign,cRLSign")
            openssl("req", "-new", "-newkey", "rsa:2048", "-nodes", "-keyout", "server.key",
                    "-out", "server.csr", "-subj", "/CN=opensearch")
            Path(directory, "extensions").write_text(
                "basicConstraints=critical,CA:FALSE\nextendedKeyUsage=serverAuth\n"
                "subjectAltName=DNS:opensearch,DNS:opensearch.fred-infra.svc.cluster.local\n")
            openssl("x509", "-req", "-in", "server.csr", "-CA", "ca.crt", "-CAkey", "ca.key",
                    "-set_serial", "1", "-days", "1", "-extfile", "extensions", "-out", "server.crt")
            for ca, name, success in (("ca", "opensearch", True),
                                      ("wrong-ca", "opensearch", False),
                                      ("ca", "wrong-name", False)):
                openssl("verify", "-CAfile", ca + ".crt", "-purpose", "sslserver",
                        "-verify_hostname", name, "server.crt", success=success)


if __name__ == "__main__":
    unittest.main()
