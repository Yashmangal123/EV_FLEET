import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        outside = tempfile.TemporaryDirectory()
        cls.addClassCleanup(outside.cleanup)
        process = subprocess.Popen([sys.executable, "-B", "-u", str(ROOT / "app.py"), "--port", "0",
                                    "--time-limit", "3"], cwd=outside.name, stdout=subprocess.PIPE,
                                   stderr=None, text=True)

        def cleanup():
            process.terminate()
            process.wait(timeout=10)
            process.stdout.close()
            print(f"Test HTTP server stopped (return code {process.returncode})")

        cls.addClassCleanup(cleanup)
        line = process.stdout.readline()
        if "listening at " not in line:
            raise RuntimeError(f"Server failed to start. Startup output {line!r}")
        cls.base = line.strip().split("listening at ", 1)[1]
        print(f"Test server started at {cls.base} from a different working directory")

    def fetch(self, path, payload=None, expected=200):
        request = Request(self.base + path, data=payload,
                          headers={"Content-Type": "application/json"} if payload is not None else {})
        try:
            response = urlopen(request, timeout=30)
        except HTTPError as error:
            response = error
        with response:
            self.assertEqual(response.status, expected)
            return response.headers.get_content_type(), response.read()

    def post(self, payload, expected=200):
        kind, body = self.fetch("/api/run", json.dumps(payload).encode(), expected)
        self.assertEqual(kind, "application/json")
        return json.loads(body)

    def test_html_and_png_endpoints(self):
        for path in ("/", "/index.html"):
            mime, body = self.fetch(path)
            self.assertEqual(mime, "text/html")
            self.assertIn(b"Run Optimization", body)
        for image in sorted((ROOT / "figures").glob("*.png")):
            mime, body = self.fetch("/figures/" + image.name)
            self.assertEqual(mime, "image/png")
            self.assertTrue(body.startswith(b"\x89PNG\r\n\x1a\n"))
        self.fetch("/figures/missing.png", expected=404)
        self.fetch("/missing", expected=404)
        self.fetch("/missing", b"{}", expected=404)

    def test_nominal_and_weighted_requests(self):
        for params in ({"K": 20, "seed": 0}, {"K": 12, "seed": 17, "grid_mult": 1.25, "w_wait": 4, "w_peak": 0}):
            result = self.post(params)
            self.assertEqual(result["params"]["K"], params["K"])
            self.assertEqual(len(result["vehicles"]), params["K"])
            hard = next(m for m in result["methods"] if m["name"] == "HARD MILP")
            self.assertTrue(hard["valid"])
            self.assertEqual(hard["served"] + hard["unserved"], params["K"])
            self.assertEqual((hard["overloads"], hard["plug_overloads"]), (0, 0))
            self.assertTrue(result["checks"] and all(result["checks"].values()))
            print(f"POST {params} -> {hard['status']}, objective={hard['obj']}, bound={hard['bound']}, gap={hard['mip_gap']}")

    def test_infeasible_request_reports_no_incumbent(self):
        result = self.post({"K": 5, "grid_mult": 0})
        self.assertIsNone(result["summary"]["easy_obj"])
        self.assertIsNone(result["summary"]["hard_obj"])
        self.assertGreater(result["summary"]["robust_background_overloads"], 0)

    def test_invalid_payloads(self):
        for body in (b"{", b"[]", b'{"K":0}', b'{"K":1.5}', b'{"seed":-1}', b'{"w_wait":NaN}', b'{"w_peak":-2}'):
            mime, response = self.fetch("/api/run", body, expected=400)
            self.assertEqual(mime, "application/json")
            self.assertIn("error", json.loads(response))


if __name__ == "__main__":
    unittest.main()
