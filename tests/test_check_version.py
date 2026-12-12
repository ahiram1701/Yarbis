import importlib.util
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "check_version", Path(__file__).resolve().parent.parent / "scripts" / "check_version.py"
)
check_version = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(check_version)


class CheckVersionTests(unittest.TestCase):
    def test_stable_tag_must_match(self):
        self.assertEqual(check_version.check("v0.2.0", "0.2.0"), "")
        self.assertIn("!=", check_version.check("v0.2.1", "0.2.0"))
        self.assertIn("'v'", check_version.check("0.2.0", "0.2.0"))
        self.assertIn("valida", check_version.check("v0.2", "0.2.0"))

    def test_prerelease_may_be_ahead_of_pyproject(self):
        self.assertEqual(check_version.check("v0.3.0-beta.1", "0.2.0"), "")
        self.assertEqual(check_version.check("v0.2.0-rc1", "0.2.0"), "")
        self.assertIn("anterior", check_version.check("v0.1.0-beta.1", "0.2.0"))

    def test_invalid_prerelease_suffix(self):
        self.assertIn("sufijo", check_version.check("v0.3.0-beta..1", "0.2.0"))
        self.assertIn("sufijo", check_version.check("v0.3.0-", "0.2.0"))
        self.assertIn("sufijo", check_version.check("v0.3.0-beta_1", "0.2.0"))


if __name__ == "__main__":
    unittest.main()
