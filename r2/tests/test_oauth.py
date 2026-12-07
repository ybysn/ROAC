"""Tests for the R2 OAuth adapter. No OAuth or model requests are made."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE))

import oauth


class OAuthTests(unittest.TestCase):
    def test_environment_only_includes_explicit_nonsecret_proxy(self):
        with patch.dict(os.environ, {key: "synthetic-value" for key in oauth.SECRET_OR_OVERRIDE_KEYS}):
            env = oauth.oauth_environment(Path("/tmp/isolated"), ("proxy.example", 8080))
        self.assertTrue(set(env).isdisjoint(oauth.SECRET_OR_OVERRIDE_KEYS))
        self.assertEqual(env["CODEX_HOME"], "/tmp/isolated/codex")
        self.assertEqual(env["HTTPS_PROXY"], "http://proxy.example:8080")

    def test_profile_selects_chatgpt_and_native_approval_policy(self):
        with tempfile.TemporaryDirectory() as folder:
            parent = Path(folder)
            home, work = parent / "private", parent / "workspace"
            work.mkdir()
            oauth.layout(home)
            oauth.set_profile(work, home, Path("/usr/bin/true"), locked=True)
            config = (home / "codex/config.toml").read_text()
        self.assertIn('forced_login_method = "chatgpt"', config)
        self.assertIn(f'"{work / "lock.txt"}" = "read"', config)
        self.assertIn("enabled = false", config)
        self.assertIn('inherit = "none"', config)

    def test_auth_meta_reads_permissions_and_never_credential_content(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            (home / "codex").mkdir()
            path = home / "codex/auth.json"
            with patch.object(Path, "open", side_effect=AssertionError("No credential content reads")):
                self.assertFalse(oauth.credential_metadata(home)["present"])
                path.touch(mode=0o600)
                self.assertTrue(oauth.credential_metadata(home)["mode_0600"])

    def test_symlink_cannot_be_accepted_as_auth_storage(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            (home / "codex").mkdir()
            (home / "codex/auth.json").symlink_to("/dev/null")
            self.assertFalse(oauth.credential_metadata(home)["mode_0600"])

    def test_private_directory_rejects_symlink(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "link"
            path.symlink_to(folder)
            with self.assertRaises(ValueError):
                oauth.private_dir(path)

    def test_noninteractive_login_does_not_start_a_child(self):
        with patch.object(oauth.subprocess, "run") as execute, patch.object(oauth.sys.stdin, "isatty", return_value=False):
            with self.assertRaises(ValueError):
                oauth.interactive_login(Path("/tmp/unused"), "A", False)
        execute.assert_not_called()

    def test_oauth_entrypoint_rejects_model_and_pilot_commands(self):
        for command in ("exec", "run", "pilot"):
            completed = subprocess.run([sys.executable, "-B", str(SOURCE / "oauth.py"), command],
                                       capture_output=True, text=True, check=False)
            self.assertEqual(completed.returncode, 2)
            self.assertIn("invalid choice", completed.stderr)
