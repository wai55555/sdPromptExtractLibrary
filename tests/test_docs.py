"""ドキュメントと版の一致テスト（完了条件：semantics_version が doc と出力の両方にある）。"""

import json
import re
import unittest

from prompt_extract import SEMANTICS_VERSION, __version__, extract
from prompt_extract.conformance import load_fixtures, repo_root

DOCS = ("README.md", "docs/phase0-inventory.md", "docs/decisions.md")


class DocumentationTest(unittest.TestCase):
    def test_version_is_documented(self):
        for name in DOCS:
            text = (repo_root() / name).read_text(encoding="utf-8")
            self.assertIn(SEMANTICS_VERSION, text, name)

    def test_version_is_in_code_and_output(self):
        self.assertEqual(SEMANTICS_VERSION, "0.2.4")
        self.assertEqual(extract([]).semantics_version, SEMANTICS_VERSION)

    def test_package_and_crate_versions_match(self):
        # パッケージ版（Python）・クレート版（Rust）も semantics_version に揃える。
        self.assertEqual(__version__, SEMANTICS_VERSION)
        pyproject = (repo_root() / "pyproject.toml").read_text(encoding="utf-8")
        py_match = re.search(r'(?m)^version = "([^"]+)"', pyproject)
        self.assertIsNotNone(py_match)
        self.assertEqual(py_match.group(1), SEMANTICS_VERSION)
        cargo = (repo_root() / "rust" / "Cargo.toml").read_text(encoding="utf-8")
        cargo_match = re.search(r'(?m)^version = "([^"]+)"', cargo)
        self.assertIsNotNone(cargo_match)
        self.assertEqual(cargo_match.group(1), SEMANTICS_VERSION)

    def test_version_is_in_every_fixture(self):
        for path, fixture in load_fixtures():
            self.assertEqual(fixture["expected"]["semantics_version"], SEMANTICS_VERSION, path.name)

    def test_spec_copy_is_unchanged(self):
        """リポジトリ内の仕様は原本（prompt-extract-library）の複製である。"""
        original = repo_root().parent / "prompt-extract-library" / "prompt-extract-library-spec.md"
        if not original.exists():
            self.skipTest("原本が同じワークスペースに無い")
        copy = (repo_root() / "docs" / "prompt-extract-library-spec.md").read_text(encoding="utf-8")
        self.assertEqual(copy, original.read_text(encoding="utf-8"))

    def test_fixture_manifest_ids_match_fixtures(self):
        manifest = json.loads((repo_root() / "tools" / "fixture_manifest.json").read_text(encoding="utf-8"))
        manifest_ids = {entry["case_id"] for entry in manifest["fixtures"]}
        fixture_ids = {path.stem for path, _ in load_fixtures()}
        self.assertEqual(manifest_ids, fixture_ids)


if __name__ == "__main__":
    unittest.main()
