"""tools/build_fixtures.py の inline_records 検証のテスト。"""

import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load_module():
    path = ROOT / "tools" / "build_fixtures.py"
    spec = importlib.util.spec_from_file_location("build_fixtures_tool", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class InlineRecordsValidationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = _load_module()

    def test_valid_record_is_accepted(self):
        records = self.module._records_from_inline({
            "inline_records": [
                {"source": "JpegComment", "keyword": None, "body": "{}"},
            ]
        })
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].source, "JpegComment")
        self.assertIsNone(records[0].keyword)

    def test_unknown_source_is_rejected(self):
        with self.assertRaises(SystemExit):
            self.module._records_from_inline({
                "inline_records": [{"source": "JpegComent", "keyword": None, "body": "{}"}],
            })

    def test_unknown_key_is_rejected(self):
        with self.assertRaises(SystemExit):
            self.module._records_from_inline({
                "inline_records": [
                    {"source": "JpegComment", "keyword": None, "body": "{}", "extra": 1},
                ],
            })

    def test_missing_keyword_key_is_rejected(self):
        with self.assertRaises(SystemExit):
            self.module._records_from_inline({
                "inline_records": [{"source": "JpegComment", "body": "{}"}],
            })

    def test_missing_source_or_body_is_rejected(self):
        with self.assertRaises(SystemExit):
            self.module._records_from_inline({
                "inline_records": [{"keyword": None, "body": "{}"}],
            })
        with self.assertRaises(SystemExit):
            self.module._records_from_inline({
                "inline_records": [{"source": "JpegComment", "keyword": None}],
            })

    def test_non_string_source_is_rejected(self):
        with self.assertRaises(SystemExit):
            self.module._records_from_inline({
                "inline_records": [{"source": ["JpegComment"], "keyword": None, "body": "{}"}],
            })

    def test_keyword_type_is_validated(self):
        with self.assertRaises(SystemExit):
            self.module._records_from_inline({
                "inline_records": [{"source": "JpegComment", "keyword": 1, "body": "{}"}],
            })

    def test_unknown_keyword_is_rejected(self):
        with self.assertRaises(SystemExit):
            self.module._records_from_inline({
                "inline_records": [{"source": "JpegComment", "keyword": "commnet", "body": "{}"}],
            })
        with self.assertRaises(SystemExit):
            self.module._records_from_inline({
                "inline_records": [{"source": "JpegComment", "keyword": "descrption", "body": "{}"}],
            })

    def test_invalid_source_keyword_combination_is_rejected(self):
        # PngText に UserComment（Exif 専用）は付かない。
        with self.assertRaises(SystemExit):
            self.module._records_from_inline({
                "inline_records": [
                    {"source": "PngText", "keyword": "UserComment", "body": "{}"},
                ],
            })
        # JpegComment は keyword 無しの生 COM 本文だけ。
        with self.assertRaises(SystemExit):
            self.module._records_from_inline({
                "inline_records": [
                    {"source": "JpegComment", "keyword": "Comment", "body": "{}"},
                ],
            })
        with self.assertRaises(SystemExit):
            self.module._records_from_inline({
                "inline_records": [
                    {"source": "JpegExif", "keyword": "prompt", "body": "{}"},
                ],
            })

    def test_valid_source_keyword_combinations_are_accepted(self):
        for source, keyword in (
            ("PngText", "prompt"),
            ("JpegExif", "UserComment"),
            ("Trailing", "parameters"),
            ("JpegComment", None),
        ):
            records = self.module._records_from_inline({
                "inline_records": [
                    {"source": source, "keyword": keyword, "body": "{}"},
                ],
            })
            self.assertEqual(len(records), 1)

    def test_inline_records_must_be_list_of_objects(self):
        with self.assertRaises(SystemExit):
            self.module._records_from_inline({"inline_records": "not-a-list"})
        with self.assertRaises(SystemExit):
            self.module._records_from_inline({"inline_records": ["not-an-object"]})

    def test_body_must_be_string(self):
        with self.assertRaises(SystemExit):
            self.module._records_from_inline({
                "inline_records": [{"source": "JpegComment", "keyword": None, "body": 1}],
            })


if __name__ == "__main__":
    unittest.main()
