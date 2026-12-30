"""フィクスチャの適合と形式のテスト（REQ-L13）。"""

import json
import unittest
from pathlib import Path

from prompt_extract import SEMANTICS_VERSION
from prompt_extract.conformance import run, load_fixtures, repo_root

FIXTURES = repo_root() / "fixtures"
OUTPUT_KEYS = {"source", "pos", "neg", "status", "provenance",
               "unconnected_texts", "semantics_version"}


class FixtureConformanceTest(unittest.TestCase):
    def test_all_fixtures_pass(self):
        total, failures = run()
        self.assertGreater(total, 0)
        self.assertEqual(failures, [], "\n".join(failures))

    def test_fixture_format(self):
        for path, fixture in load_fixtures():
            self.assertEqual(fixture["case_id"], path.stem, path.name)
            self.assertEqual(path.stem, Path(fixture["case_id"]).stem)
            self.assertIn("note", fixture)
            self.assertIn("origin", fixture)
            self.assertEqual(set(fixture["expected"]), OUTPUT_KEYS, path.name)
            self.assertEqual(fixture["expected"]["semantics_version"], SEMANTICS_VERSION,
                             f"{path.name}: semantics_version")
            self.assertIsInstance(fixture["input"]["records"], list)
            self.assertTrue(fixture["input"]["records"], path.name)
            for record in fixture["input"]["records"]:
                self.assertEqual(set(record), {"source", "keyword", "body"}, path.name)
                self.assertIsInstance(record["body"], str)

    def test_status_matches_pos(self):
        for path, fixture in load_fixtures():
            expected = fixture["expected"]
            if expected["status"] == "extracted":
                self.assertIsInstance(expected["pos"], str, path.name)
                self.assertIsInstance(expected["neg"], str, path.name)
            else:
                self.assertIsNone(expected["pos"], path.name)
                self.assertIsNone(expected["neg"], path.name)

    def test_required_cases_exist(self):
        ids = {path.stem for path, _ in load_fixtures()}
        required = {
            # 生成元ごとの実サンプル
            "novelai-description-with-uc",
            "a1111-parameters-split",
            "swarmui-image-params",
            "invokeai-metadata",
            # ComfyUI の必須ケース
            "comfyui-prompt-ksampler-literal",
            "comfyui-workflow-ksampler",
            "comfyui-workflow-parameters-fallback",
            "comfyui-prompt-multi-anchor-agree",
            "comfyui-prompt-multi-anchor-mismatch",
            "comfyui-prompt-unconnected-text",
            "comfyui-prompt-samplercustom-cfgguider",
            "comfyui-prompt-basicguider-single-conditioning",
            # 追加の実サンプルケース
            "comfyui-prompt-parameters-fallback",
            "comfyui-prompt-cr-combine-prompt",
            "comfyui-prompt-ksampler-inspire",
            "comfyui-prompt-multi-anchor-unresolved",
            "jpeg-com-novelai-json",
            # 既存実装の回帰ケースから移植した合成グラフ
            "comfyui-prompt-plain-clip-text-encode",
            "comfyui-prompt-ltx-api-cfgguider",
            "comfyui-workflow-ltx",
        }
        self.assertEqual(required - ids, set())

    def test_fixtures_are_reproducible_from_manifest(self):
        """fixtures/ が manifest の再生成結果と一致する。"""
        import subprocess
        import sys
        script = repo_root() / "tools" / "build_fixtures.py"
        result = subprocess.run([sys.executable, str(script), "--check"],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


class DirectoryHandlingTest(unittest.TestCase):
    def test_missing_fixtures_are_reported(self):
        total, failures = run(repo_root() / "docs" / "__no_fixtures__")
        self.assertEqual(total, 0)
        self.assertTrue(failures)


class RunnerDetectsMismatchTest(unittest.TestCase):
    """ランナーが「一致しない」を実際に検出することの確認（自己検査）。"""

    def test_wrong_expected_is_reported(self):
        import tempfile
        source = sorted(FIXTURES.rglob("*.json"))[0]
        fixture = json.loads(source.read_text(encoding="utf-8"))
        fixture["expected"]["pos"] = "definitely not the extracted text"
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / source.name
            target.write_text(json.dumps(fixture, ensure_ascii=False), encoding="utf-8")
            total, failures = run(Path(directory))
        self.assertEqual(total, 1)
        self.assertEqual(len(failures), 1)
        self.assertIn("pos", failures[0])

    def test_case_id_must_match_file_name(self):
        import tempfile
        source = sorted(FIXTURES.rglob("*.json"))[0]
        fixture = json.loads(source.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "renamed.json"
            target.write_text(json.dumps(fixture, ensure_ascii=False), encoding="utf-8")
            total, failures = run(Path(directory))
        self.assertEqual(len(failures), 1)
        self.assertIn("case_id", failures[0])


if __name__ == "__main__":
    unittest.main()
