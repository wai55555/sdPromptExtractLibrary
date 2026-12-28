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

    def test_body_must_be_string(self):
        with self.assertRaises(SystemExit):
            self.module._records_from_inline({
                "inline_records": [{"source": "JpegComment", "keyword": None, "body": 1}],
            })


if __name__ == "__main__":
    unittest.main()
