import tempfile
import unittest
from pathlib import Path

from deploy.preparar_despliegue import TEMPLATES, render_deployment


class DeploymentTemplateTests(unittest.TestCase):
    def test_render_replaces_domain_in_all_templates(self):
        with tempfile.TemporaryDirectory() as directory:
            written = render_deployment("admin.ejemplo.ec", directory)
            self.assertEqual(len(written), len(TEMPLATES))
            for path in written:
                content = path.read_text(encoding="utf-8")
                self.assertNotIn("__DOMAIN__", content)
            nginx = (Path(directory) / "nginx/tpvbus.conf").read_text(encoding="utf-8")
            self.assertIn("server_name admin.ejemplo.ec;", nginx)
            self.assertIn("/etc/letsencrypt/live/admin.ejemplo.ec/fullchain.pem", nginx)
            proxy = (Path(directory) / "nginx/snippets/tpvbus-proxy.conf").read_text(encoding="utf-8")
            self.assertIn("proxy_pass", (Path(directory) / "nginx/tpvbus.conf").read_text(encoding="utf-8"))
            self.assertIn("X-Real-IP", proxy)

    def test_render_rejects_invalid_domain(self):
        with tempfile.TemporaryDirectory() as directory:
            for invalid in ("", "localhost", "https://admin.ejemplo.ec", "admin ejemplo.ec", "../x.ec"):
                with self.assertRaises(ValueError):
                    render_deployment(invalid, directory)


if __name__ == "__main__":
    unittest.main()
