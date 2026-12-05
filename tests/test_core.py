"""Tests run against a throwaway defaults domain; real Spotlight settings are never touched.

    python -m unittest discover tests
"""

import os
import plistlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TEST_DOMAIN = "dev.spotlighttuner.test"
os.environ["SPOTLIGHT_TUNER_DOMAIN"] = TEST_DOMAIN
os.environ["SPOTLIGHT_TUNER_BACKUP_DIR"] = tempfile.mkdtemp(prefix="spotlight-tuner-test-")

from spotlight_tuner import core  # noqa: E402

SAMPLE = {
    "com.apple.finder": True,
    "com.apple.Safari": True,
    "com.google.Chrome": True,
    "com.apple.Preview": True,
    "com.apple.mail": True,
    "com.apple.parsecd": True,
    "com.apple.Battery-Settings.extension": True,
    "com.apple.loginwindow": True,
    "notion.id": True,
}


def read_state():
    out = subprocess.run(["defaults", "export", TEST_DOMAIN, "-"], capture_output=True, check=True).stdout
    return plistlib.loads(out)


@unittest.skipUnless(sys.platform == "darwin", "macOS only")
class CoreTests(unittest.TestCase):
    def setUp(self):
        assert core.DOMAIN == TEST_DOMAIN and core.TEST_MODE
        assert core.SPOTLIGHT_DOMAIN != "com.apple.Spotlight"
        xml = plistlib.dumps(SAMPLE, fmt=plistlib.FMT_XML).decode()
        body = xml[xml.index("<dict"): xml.rindex("</dict>") + 7]
        subprocess.run(["defaults", "write", TEST_DOMAIN, core.APPS_KEY, body], check=True)
        subprocess.run(["defaults", "write", core.SPOTLIGHT_DOMAIN, core.CLIPBOARD_KEY, "-bool", "true"], check=True)

    def tearDown(self):
        subprocess.run(["defaults", "delete", TEST_DOMAIN], capture_output=True)
        subprocess.run(["defaults", "delete", core.SPOTLIGHT_DOMAIN], capture_output=True)

    def test_groups(self):
        g = core.group_for
        self.assertEqual(g("com.apple.finder"), core.FILES)
        self.assertEqual(g("com.apple.Safari.WebApp"), core.BROWSERS)
        self.assertEqual(g("com.openai.atlas.web"), core.BROWSERS)
        self.assertEqual(g("com.apple.Preview"), core.DOCS)
        self.assertEqual(g("com.apple.Battery-Settings.extension"), core.SETTINGS)
        self.assertEqual(g("com.apple.parsecd"), core.SUGGEST)
        self.assertEqual(g("com.apple.mail"), core.PERSONAL)
        self.assertEqual(g("notion.id"), core.THIRD_PARTY)
        self.assertEqual(g("com.apple.Terminal"), core.THIRD_PARTY)
        self.assertEqual(g("com.apple.loginwindow"), core.SYSTEM)

    def test_load(self):
        sources = core.load_sources()
        self.assertEqual({s.bundle_id for s in sources}, set(SAMPLE))
        self.assertEqual(sources[0].group, core.FILES)  # sorted by group order
        self.assertIs(core.clipboard_enabled(), True)

    def test_apply_preset_and_restore(self):
        state = core.preset_state("Apps & files only", SAMPLE)
        backup = core.apply(state, clipboard=False)
        new = read_state()[core.APPS_KEY]
        self.assertTrue(new["com.apple.finder"])
        self.assertTrue(new["com.apple.Preview"])
        self.assertTrue(new["com.apple.Battery-Settings.extension"])
        self.assertFalse(new["com.apple.Safari"])
        self.assertFalse(new["com.google.Chrome"])
        self.assertFalse(new["com.apple.parsecd"])
        self.assertFalse(new["notion.id"])
        self.assertIs(core.clipboard_enabled(), False)
        self.assertTrue(backup.exists())

        core.restore(backup)
        self.assertEqual(read_state()[core.APPS_KEY], SAMPLE)
        self.assertIs(core.clipboard_enabled(), True)

    def test_partial_apply_keeps_other_keys(self):
        core.apply({"com.apple.Safari": False})
        new = read_state()[core.APPS_KEY]
        self.assertFalse(new["com.apple.Safari"])
        self.assertEqual(len(new), len(SAMPLE))
        self.assertTrue(new["com.google.Chrome"])

    def test_pretty_names(self):
        self.assertEqual(core.pretty_name("com.apple.Battery-Settings.extension", {}), "Battery")
        self.assertEqual(core.pretty_name("com.apple.parsecd", {}), "Spotlight online suggestions")
        self.assertEqual(core.pretty_name("com.example.FooBar", {}), "Foo Bar")
        self.assertEqual(core.pretty_name("x.y", {"x.y": "Thing"}), "Thing")


if __name__ == "__main__":
    unittest.main()
