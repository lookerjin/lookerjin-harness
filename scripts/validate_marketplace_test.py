#!/usr/bin/env python3

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import validate_marketplace as validator


class RemoteCodexCatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.repo = Path(temp.name)
        cls.git("init", "-q", "-b", "main")
        cls.old_path = "plugins/open-code-review"
        cls.codex_path = f"{cls.old_path}/codex"
        cls.write_json(f"{cls.old_path}/plugin.json", {"name": "open-code-review"})
        cls.write_json(
            f"{cls.codex_path}/.codex-plugin/plugin.json",
            {"name": "open-code-review-codex"},
        )
        cls.write_json(validator.CODEX_CATALOG_PATH, {"plugins": [
            {"name": "open-code-review-codex", "source": {
                "source": "local", "path": f"./{cls.codex_path}",
            }},
            {"name": "other-entry", "source": "./plugins/other"},
        ]})
        cls.good = cls.commit("advertise the Codex package")
        (cls.repo / validator.CODEX_CATALOG_PATH).write_text("{bad json", encoding="utf-8")
        cls.invalid = cls.commit("invalid catalog")
        (cls.repo / validator.CODEX_CATALOG_PATH).unlink()
        cls.missing = cls.commit("no catalog")

    @classmethod
    def git(cls, *args):
        return subprocess.run(
            ["git", "-C", str(cls.repo), *args],
            check=True, capture_output=True, text=True,
        ).stdout.strip()

    @classmethod
    def commit(cls, message):
        cls.git("add", "-A")
        cls.git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                "commit", "-qm", message)
        return cls.git("rev-parse", "HEAD")

    @classmethod
    def write_json(cls, path, value):
        dest = cls.repo / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(value), encoding="utf-8")

    def validate(self, name, path, commit, *, opt_in=True):
        # Use real Git fetch/show against a local fixture; opt in that URL only.
        url = self.repo.as_uri()
        scope = {self.repo.as_posix().lower()} if opt_in else set()
        with patch.object(validator, "CODEX_CATALOG_REPOS", scope):
            validator.validate_remote_git(name, {
                "source": "git-subdir", "url": url, "path": path, "sha": commit,
            })

    def test_existing_matching_manifest_is_not_enough(self):
        self.assertTrue(validator.remote_manifest_exists(self.repo, self.good, self.old_path))
        old_manifest = json.loads(self.git("show", f"{self.good}:{self.old_path}/plugin.json"))
        self.assertEqual(old_manifest["name"], "open-code-review")
        with self.assertRaisesRegex(validator.ValidationError, "not advertised"):
            self.validate("open-code-review", self.old_path, self.good)

    def test_new_path_with_wrong_id_is_rejected(self):
        with self.assertRaisesRegex(validator.ValidationError, "not advertised"):
            self.validate("open-code-review", self.codex_path, self.good)

    def test_advertised_entry_uses_the_fetched_commit_not_current_tip(self):
        for path in (self.codex_path, f"./{self.codex_path}/"):
            with self.subTest(path=path):
                self.validate("open-code-review-codex", path, self.good)

    def test_missing_or_invalid_catalog_is_reported_at_resolved_commit(self):
        for commit in (self.invalid, self.missing):
            with self.subTest(commit=commit):
                with self.assertRaisesRegex(validator.ValidationError, commit[:12] + ".*could not read"):
                    self.validate("open-code-review-codex", self.codex_path, commit)

    def test_non_opted_in_repository_keeps_existence_check(self):
        self.validate("open-code-review", self.old_path, self.missing, opt_in=False)
        self.validate("open-code-review-codex", self.codex_path, self.missing, opt_in=False)

    def test_catalog_scope_matches_only_expected_github_repo(self):
        self.assertTrue(validator.follows_upstream_codex_catalog(
            validator.normalize_git_url("Alibaba/Open-Code-Review")))
        self.assertTrue(validator.follows_upstream_codex_catalog(
            "https://github.com/alibaba/open-code-review"))
        self.assertFalse(validator.follows_upstream_codex_catalog(
            "https://github.com/JetBrains/go-modern-guidelines.git"))
        self.assertFalse(validator.follows_upstream_codex_catalog(
            "https://example.invalid/alibaba/open-code-review"))


if __name__ == "__main__":
    unittest.main()
