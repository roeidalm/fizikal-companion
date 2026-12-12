import importlib.util
import hashlib
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from scripts.audit_publication import audit, scan_text

ROOT = Path(__file__).resolve().parents[1]


class PublicationTests(TestCase):
    def test_runtime_state_is_refused_even_without_a_known_secret_pattern(self):
        from scripts.audit_publication import runtime_path
        for name in ["settings.json", "state/demo-state.json", "credentials.json", "runtime/notes.txt",
                     "data/plain.json", ".local/unknown.txt", "key.agekey", ".env.production", "file.har"]:
            self.assertTrue(runtime_path(name), name)
        for name in [".env.example", "research/snapshot-auth-findings.json", "tests/test_settings.py"]:
            self.assertFalse(runtime_path(name), name)
    def test_reviewed_binary_requires_both_exact_path_and_hash(self):
        from scripts.audit_publication import reviewed_binary
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "research").mkdir()
            content = b"reviewed\0brand-fixture"
            (root / "research/reviewed-brand-assets.json").write_text(json.dumps({
                "assets": {"brand/icon.png": hashlib.sha256(content).hexdigest()}}))
            self.assertTrue(reviewed_binary(root, "brand/icon.png", content))
            self.assertFalse(reviewed_binary(root, "brand/icon.png", content + b"changed"))
            self.assertFalse(reviewed_binary(root, "runtime/data.png", content))

    def test_console_home_url_is_not_a_local_home_path(self):
        self.assertEqual(scan_text("https://console.cloud.google.com/home/dashboard", "fixture"), [])
        self.assertTrue(scan_text("/home/" + "private-user/project", "fixture"))

    def test_translated_field_label_is_not_a_credential_exemption_for_other_values(self):
        self.assertEqual(scan_text('"api_key": "Companion API key"', "translations/en.json"), [])
        self.assertTrue(scan_text('"api_key": "' + "a" * 32 + '"', "translations/en.json"))

    def test_findings_never_contain_the_suspected_value(self):
        values = ["ghp_" + "a" * 36, "/Users/" + "private-user/file", "member" + "@private-mail.tld",
                  "050" + "0000000", "-" * 5 + "BEGIN PRIVATE KEY" + "-" * 5,
                  "AGE-SECRET-" + "KEY-1" + "A" * 40]
        for value in values:
            result = scan_text(value, "fixture.txt")
            self.assertTrue(result, value[:5])
            self.assertNotIn(value, str(result))

    def test_export_omits_ignored_secrets_and_replaces_only_publication_history(self):
        with TemporaryDirectory() as tmp:
            source, target = Path(tmp) / "source", Path(tmp) / "publication"
            source.mkdir()
            subprocess.run(["git", "init", "-b", "main", str(source)], check=True, capture_output=True)
            (source / ".gitignore").write_text("runtime/\n")
            (source / "README.md").write_text("Synthetic demo only.\n")
            (source / "runtime").mkdir()
            secret = "ghp_" + "a" * 36
            (source / "runtime/access.key").write_text(secret)
            subprocess.run(["git", "-C", str(source), "add", "."], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(source), "-c", "user.name=Example Author",
                            "-c", "user.email=author@example.invalid", "-c", "commit.gpgsign=false",
                            "-c", "core.hooksPath=/dev/null", "commit", "-m", "Local history"],
                           check=True, capture_output=True)
            script = ROOT / "scripts/prepare_publication.py"
            subprocess.run(["python3", str(script), "--root", str(source), str(target)],
                           check=True, capture_output=True)
            self.assertFalse((target / "runtime").exists())
            self.assertEqual((source / "runtime/access.key").read_text(), secret)
            self.assertTrue(audit(target)["passed"])
            self.assertFalse(audit(source)["passed"])
            result = subprocess.run(["python3", str(script), "--root", str(source), str(target)],
                                    capture_output=True)
            self.assertNotEqual(result.returncode, 0)
