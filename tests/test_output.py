"""出力構造（REQ-L2）と状態の表現のテスト。"""

import json
import unittest

from prompt_extract import Record, SEMANTICS_VERSION, extract, extract_dict
from prompt_extract.records import SOURCES


class OutputStructureTest(unittest.TestCase):
    def test_all_fields_present(self):
        result = extract_dict([])
        self.assertEqual(
            set(result),
            {"source", "pos", "neg", "status", "provenance",
             "unconnected_texts", "semantics_version"},
        )

    def test_unextracted_is_none_not_empty_string(self):
        result = extract([Record(source="PngText", keyword="Comment", body='{"uc": "u"}')])
        self.assertEqual(result.status, "unextracted")
        self.assertIsNone(result.pos)
        self.assertIsNone(result.neg)

    def test_extracted_without_negative_is_empty_string(self):
        result = extract([Record(source="PngText", keyword="Description", body="pos")])
        self.assertEqual(result.status, "extracted")
        self.assertEqual(result.neg, "")

    def test_semantics_version_is_returned_everywhere(self):
        for records in ([], [Record(source="PngText", keyword="Description", body="p")]):
            self.assertEqual(extract(records).semantics_version, SEMANTICS_VERSION)

    def test_no_records_is_source_none(self):
        result = extract([])
        self.assertEqual(result.source, "none")
        self.assertEqual(result.status, "unextracted")
        self.assertEqual(result.provenance, {"kind": "none"})

    def test_read_error_is_source_error(self):
        result = extract([Record(source="PngText", keyword="Description", body="p")], read_error=True)
        self.assertEqual(result.source, "error")
        self.assertEqual(result.status, "unextracted")
        self.assertEqual(result.provenance["kind"], "error")

    def test_source_names_are_from_the_importer_set(self):
        allowed = {"novelai", "comfyui", "a1111", "swarmui", "invokeai", "unknown", "none", "error"}
        for source in ("PngText", "PngXmp", "JpegComment", "Trailing"):
            self.assertIn(extract([Record(source=source, keyword="Description", body="p")]).source, allowed)

    def test_provenance_always_has_kind(self):
        cases = [
            [],
            [Record(source="PngText", keyword="Description", body="p")],
            [Record(source="PngText", keyword="Comment", body='{"prompt": "x"}')],
            [Record(source="PngXmp", keyword="prompt", body="{}")],
        ]
        for records in cases:
            provenance = extract(records).provenance
            self.assertIsInstance(provenance, dict)
            self.assertIn("kind", provenance)

    def test_dict_input_is_accepted(self):
        result = extract_dict([
            {"source": "PngText", "keyword": "Description", "body": "p"},
        ])
        self.assertEqual(result["pos"], "p")

    def test_source_constants_match_fast_meta(self):
        self.assertIn("PngText", SOURCES)
        self.assertIn("Trailing", SOURCES)
        self.assertEqual(len(SOURCES), 14)

    def test_json_serialisable(self):
        result = extract([Record(source="PngText", keyword="Description", body="p")])
        json.dumps(result.as_dict(), ensure_ascii=False)


class PartialExtractionTest(unittest.TestCase):
    def test_positive_only_from_comfyui(self):
        graph = {
            "6": {"class_type": "KSampler", "inputs": {"positive": ["7", 0]}},
            "7": {"class_type": "CLIPTextEncode", "inputs": {"text": "pos"}},
        }
        result = extract([Record(source="PngText", keyword="prompt",
                                 body=json.dumps(graph))])
        self.assertEqual(result.status, "extracted")
        self.assertEqual(result.neg, "")

    def test_blank_text_node_is_not_a_prompt(self):
        graph = {
            "6": {"class_type": "KSampler",
                  "inputs": {"positive": ["7", 0], "negative": ["8", 0]}},
            "7": {"class_type": "CLIPTextEncode", "inputs": {"text": ""}},
            "8": {"class_type": "CLIPTextEncode", "inputs": {"text": ""}},
        }
        result = extract([Record(source="PngText", keyword="prompt",
                                 body=json.dumps(graph))])
        self.assertEqual(result.status, "unextracted")


if __name__ == "__main__":
    unittest.main()
