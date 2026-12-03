import inspect
import re
import unittest
from pathlib import Path

import gzw_data
from gzw_data import GzwDataClient, _version

ROOT = Path(__file__).resolve().parent.parent


class VersionTests(unittest.TestCase):
    def test_package_and_pyproject_versions_match(self):
        text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        match = re.search(r'^version = "([^"]+)"', text, re.MULTILINE)
        self.assertIsNotNone(match)
        self.assertEqual(_version.__version__, match.group(1))
        self.assertEqual(gzw_data.__version__, match.group(1))

    def test_user_agent_carries_the_version(self):
        default = inspect.signature(GzwDataClient.__init__).parameters["user_agent"].default
        self.assertEqual(default, f"gzw-data-python/{gzw_data.__version__}")
        self.assertEqual(GzwDataClient().user_agent, default)


if __name__ == "__main__":
    unittest.main()
