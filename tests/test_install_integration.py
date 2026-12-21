"""Check scoped installation, restart idempotency and safe updates."""
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

APP = Path(__file__).parents[1] / "little_radio_audio"
sys.path.insert(0, str(APP))
from install_integration import install, InstallError, MARKER, fingerprints


class InstallTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.config = self.root / "config"
        self.config.mkdir()
        (self.config / "configuration.yaml").write_text("default_config:\n")
        self.source = self.root / "bundle"
        shutil.copytree(APP / "bundled_integration/little_radio", self.source)
        self.dest = self.config / "custom_components/little_radio"

    def bump(self, version):
        f = self.source / "manifest.json"
        m = json.loads(f.read_text())
        m["version"] = version
        f.write_text(json.dumps(m))

    def test_fresh_install_and_idempotence(self):
        self.assertEqual(install(self.config, self.source), "installed")
        self.assertEqual(fingerprints(self.source), fingerprints(self.dest))
        self.assertTrue((self.dest / MARKER).is_file())
        self.assertEqual(install(self.config, self.source), "unchanged")
        self.assertEqual((self.config / "configuration.yaml").read_text(), "default_config:\n")
        self.assertFalse((self.config / ".storage").exists())

    def test_update_preserves_unrelated_files(self):
        install(self.config, self.source)
        other = self.dest.parent / "other"
        other.mkdir()
        (other / "keep.txt").write_text("keep")
        (self.dest / "__pycache__").mkdir()
        (self.dest / "__pycache__/file.pyc").write_bytes(b"cache")
        self.bump("3.2.0")
        self.assertEqual(install(self.config, self.source), "updated")
        self.assertEqual(fingerprints(self.source), fingerprints(self.dest))
        self.assertEqual((other / "keep.txt").read_text(), "keep")

    def test_unmanaged_conflict(self):
        self.dest.mkdir(parents=True)
        (self.dest / "existing.py").write_text("keep existing")
        with self.assertRaisesRegex(InstallError, "independently installed"):
            install(self.config, self.source)
        self.assertEqual((self.dest / "existing.py").read_text(), "keep existing")

    def test_modified_managed_copy_not_overwritten(self):
        install(self.config, self.source)
        (self.dest / "api.py").write_text("# customized")
        self.bump("3.2.0")
        with self.assertRaisesRegex(InstallError, "modified"):
            install(self.config, self.source)
        self.assertEqual((self.dest / "api.py").read_text(), "# customized")

    def test_unmanaged_identical_copy_not_adopted(self):
        self.dest.parent.mkdir()
        shutil.copytree(self.source, self.dest)
        self.assertEqual(install(self.config, self.source), "unchanged")
        self.assertFalse((self.dest / MARKER).exists())

    def test_no_downgrade(self):
        self.bump("3.2.0")
        install(self.config, self.source)
        self.bump("3.0.0")
        with self.assertRaisesRegex(InstallError, "equal or newer"):
            install(self.config, self.source)
        self.assertEqual(json.loads((self.dest / "manifest.json").read_text())["version"], "3.2.0")

    def test_symlink_dest_rejected(self):
        external = self.root / "external"
        external.mkdir()
        self.dest.parent.mkdir()
        self.dest.symlink_to(external, target_is_directory=True)
        with self.assertRaises(InstallError):
            install(self.config, self.source)
        self.assertEqual(list(external.iterdir()), [])

    def test_symlink_parent_rejected(self):
        external = self.root / "external"
        external.mkdir()
        self.dest.parent.symlink_to(external, target_is_directory=True)
        with self.assertRaises(InstallError):
            install(self.config, self.source)
        self.assertEqual(list(external.iterdir()), [])

    def test_rollback_if_staged_rename_fails(self):
        install(self.config, self.source)
        previous = fingerprints(self.dest)
        self.bump("3.2.0")
        orig = Path.rename
        def fake_rename(path, dest):
            if path.name == "new":
                raise OSError("simulated rename failure")
            return orig(path, dest)
        with patch.object(Path, "rename", fake_rename), self.assertRaises(OSError):
            install(self.config, self.source)
        self.assertEqual(fingerprints(self.dest), previous)


if __name__ == "__main__":
    unittest.main()
