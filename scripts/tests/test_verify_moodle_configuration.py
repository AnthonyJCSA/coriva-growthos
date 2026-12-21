"""Local verifier regression tests; no Docker or network required."""
import hashlib
import importlib.util
import subprocess
import unittest
from pathlib import Path


P = Path(__file__).resolve().parents[1] / "verify_moodle_configuration.py"
SPEC = importlib.util.spec_from_file_location("local_config_test", P)
local = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(local)


class LocalConfigTests(unittest.TestCase):
    def test_compare_both_services(self):
        digest = hashlib.sha256(b"placeholder").hexdigest()
        seen, lines = [], []

        def reader(name):
            seen.append(name)
            return {"state": "configured", "digest": digest, "diagnostics": "5.5.0-rc1-hf1"}

        self.assertTrue(local.compare_services(digest, reader, lines.append))
        self.assertEqual(seen, ["api", "worker"])
        self.assertNotIn(digest, "\n".join(lines))

    def test_mismatch_and_exception_do_not_leak(self):
        digest = hashlib.sha256(b"placeholder").hexdigest()
        lines = []

        def reader(name):
            if name == "api":
                return {"state": "configured", "digest": "0"*64, "diagnostics": "5.5.0-rc1-hf2"}
            raise subprocess.CalledProcessError(1, ["PRIVATE"], output="PRIVATE")

        self.assertFalse(local.compare_services(digest, reader, lines.append))
        self.assertIn("coincide=False", lines[0])
        self.assertNotIn("PRIVATE", "\n".join(lines))
        self.assertNotIn(digest, "\n".join(lines))


if __name__ == "__main__":
    unittest.main()
