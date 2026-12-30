"""フラット形式（REQ-L6）と生成元の判定のテスト。

規範は仕様 §3。
"""

import json
import unittest

from prompt_extract import Record, extract
from prompt_extract.flat import (
    A1111,
    INVOKEAI,
    NOVELAI,
    SWARMUI,
    UNKNOWN,
    looks_like_parameters,
    novelai_pair,
    split_a1111,
)


def records(*items):
    return [Record(source=source, keyword=keyword, body=body) for source, keyword, body in items]


class A1111SplitTest(unittest.TestCase):
    def test_negative_prompt_and_steps(self):
        pos, neg = split_a1111("a, b\nNegative prompt: bad\nSteps: 20, Sampler: euler")
        self.assertEqual(pos, "a, b")
        self.assertEqual(neg, "bad")

    def test_without_negative_prompt(self):
        pos, neg = split_a1111("a, b\nSteps: 20, Sampler: euler")
        self.assertEqual(pos, "a, b")
        self.assertEqual(neg, "")

    def test_without_parameters_line(self):
        pos, neg = split_a1111("a, b\nNegative prompt: bad\nmore bad")
        self.assertEqual(pos, "a, b")
        self.assertEqual(neg, "bad\nmore bad")

    def test_only_first_negative_prompt_splits(self):
        pos, neg = split_a1111("a\nNegative prompt: b\nNegative prompt: c")
        self.assertEqual(pos, "a")
        self.assertEqual(neg, "b\nNegative prompt: c")

    def test_crlf_and_trailing_blank_lines(self):
        pos, neg = split_a1111("a\r\nNegative prompt: b\r\n\r\n")
        self.assertEqual(pos, "a")
        self.assertEqual(neg, "b")

    def test_no_normalization_of_prompt_text(self):
        pos, neg = split_a1111("  spaced ,, tags \nNegative prompt: (bad:1.2),  x ")
        self.assertEqual(pos, "  spaced ,, tags ")
        self.assertEqual(neg, "(bad:1.2),  x ")

    def test_negative_prompt_prefix_space_is_removed(self):
        _, neg = split_a1111("a\nNegative prompt: bad")
        self.assertEqual(neg, "bad")

    def test_looks_like_parameters(self):
        self.assertTrue(looks_like_parameters("x\nNegative prompt: y"))
        self.assertTrue(looks_like_parameters("x\nSteps: 1"))
        self.assertFalse(looks_like_parameters("just a prompt"))
        self.assertFalse(looks_like_parameters(""))


class NovelAITest(unittest.TestCase):
    def test_description_and_uc(self):
        result = extract(records(
            ("PngText", "Comment", '{"prompt": "p", "uc": "u"}'),
            ("PngText", "Description", "d"),
        ))
        self.assertEqual(result.source, NOVELAI)
        self.assertEqual((result.pos, result.neg), ("d", "u"))
        self.assertEqual(result.provenance["kind"], "novelai.comment_uc")

    def test_comment_prompt_is_used_without_description(self):
        result = extract(records(("PngText", "Comment", '{"prompt": "from comment", "uc": "u"}')))
        self.assertEqual(result.source, NOVELAI)
        self.assertEqual(result.pos, "from comment")

    def test_comment_without_uc_is_extracted_with_empty_negative(self):
        result = extract(records(
            ("PngText", "Comment", '{"prompt": "p"}'),
            ("PngText", "Description", "d"),
        ))
        self.assertEqual(result.status, "extracted")
        self.assertEqual(result.neg, "")
        self.assertEqual(result.provenance["kind"], "novelai.comment_prompt")

    def test_comment_without_prompt_or_uc_is_not_novelai(self):
        self.assertIsNone(novelai_pair('{"other": 1}', "d"))
        result = extract(records(
            ("PngText", "Comment", '{"other": 1}'),
            ("PngText", "Description", "d"),
        ))
        self.assertEqual(result.source, UNKNOWN)
        self.assertEqual(result.pos, "d")

    def test_description_alone_is_unknown_source(self):
        result = extract(records(("PngText", "Description", "only description")))
        self.assertEqual(result.source, UNKNOWN)
        self.assertEqual(result.status, "extracted")
        self.assertEqual(result.provenance["kind"], "unknown.description")

    def test_xmp_description_is_not_used(self):
        # レコードはあるが生成元を判定できない → source は unknown（仕様 §3）。
        result = extract(records(("PngXmp", "Description", "xmp text")))
        self.assertEqual(result.source, "unknown")
        self.assertIsNone(result.pos)


class SwarmAndInvokeTest(unittest.TestCase):
    SWARM = ('{"sui_image_params": {"prompt": "sw", "negativeprompt": "sw-neg"},'
             ' "sui_extra_data": {}}')

    def test_swarmui_from_parameters_chunk(self):
        result = extract(records(("PngText", "parameters", self.SWARM)))
        self.assertEqual(result.source, SWARMUI)
        self.assertEqual((result.pos, result.neg), ("sw", "sw-neg"))
        self.assertEqual(result.provenance["kind"], "swarmui.sui_image_params")

    def test_swarmui_from_exif_usercomment(self):
        result = extract(records(("JpegExif", "UserComment", self.SWARM)))
        self.assertEqual(result.source, SWARMUI)

    def test_invokeai_metadata(self):
        body = '{"positive_prompt": "ip", "negative_prompt": "in"}'
        result = extract(records(("PngText", "invokeai_metadata", body)))
        self.assertEqual(result.source, INVOKEAI)
        self.assertEqual((result.pos, result.neg), ("ip", "in"))

    def test_invokeai_without_negative(self):
        result = extract(records(("PngText", "invokeai_metadata", '{"positive_prompt": "ip"}')))
        self.assertEqual((result.pos, result.neg), ("ip", ""))

    def test_legacy_sd_metadata_is_not_implemented(self):
        # InvokeAI 旧 sd-metadata 形式は仕様 §3 の対象外（D-21）。
        result = extract(records(("PngText", "sd-metadata", '{"image": {"prompt": "x"}}')))
        self.assertEqual(result.source, "unknown")
        self.assertIsNone(result.pos)


class PriorityTest(unittest.TestCase):
    def test_novelai_wins_over_a1111(self):
        result = extract(records(
            ("PngText", "Comment", '{"prompt": "np", "uc": "nu"}'),
            ("PngText", "parameters", "a1111 pos\nNegative prompt: a1111 neg"),
        ))
        self.assertEqual(result.source, NOVELAI)

    def test_comfyui_wins_over_a1111(self):
        graph = ('{"1": {"class_type": "KSampler", "inputs": {"positive": ["2", 0],'
                 ' "negative": ["3", 0]}},'
                 ' "2": {"class_type": "CLIPTextEncode", "inputs": {"text": "cp"}},'
                 ' "3": {"class_type": "CLIPTextEncode", "inputs": {"text": "cn"}}}')
        result = extract(records(
            ("PngText", "prompt", graph),
            ("PngText", "parameters", "a1111 pos\nNegative prompt: a1111 neg"),
        ))
        self.assertEqual(result.source, "comfyui")
        self.assertEqual(result.pos, "cp")

    def test_a1111_wins_over_swarmui(self):
        result = extract(records(
            ("PngText", "parameters", "a1111 pos\nNegative prompt: a1111 neg"),
            ("PngText", "UserComment", '{"sui_image_params": {"prompt": "sw"}}'),
        ))
        self.assertEqual(result.source, A1111)

    def test_detected_source_is_reported_when_pos_is_missing(self):
        # 生成元は判定できたが pos が取れない → source はその生成元、status は未抽出。
        result = extract(records(("PngText", "Comment", '{"uc": "u"}')))
        self.assertEqual(result.source, NOVELAI)
        self.assertEqual(result.status, "unextracted")
        self.assertIsNone(result.pos)


class RoutingTest(unittest.TestCase):
    def test_xmp_records_are_ignored_for_routing(self):
        self.assertEqual(extract(records(
            ("PngXmp", "parameters", "a\nNegative prompt: b"))).source, "unknown")

    def test_jpeg_comment_parameters_is_a1111(self):
        result = extract(records(("JpegComment", None, "p\nNegative prompt: n\nSteps: 1")))
        self.assertEqual(result.source, A1111)
        self.assertEqual((result.pos, result.neg), ("p", "n"))

    def test_exif_imagedescription_parameters_is_a1111(self):
        result = extract(records(("JpegExif", "ImageDescription", "p\nNegative prompt: n")))
        self.assertEqual(result.source, A1111)

    def test_json_parameters_without_swarm_keys_is_ignored(self):
        result = extract(records(("PngText", "parameters", '{"not": "swarm"}')))
        self.assertEqual(result.source, "unknown")
        self.assertIsNone(result.pos)

    # --- JPEG COM の NovelAI 設定 JSON ---------------------------------
    NOVELAI_JSON = '{"prompt": "synthetic pos", "uc": "synthetic neg", "steps": 28, "scale": 5.1}'

    def test_novelai_json_in_jpeg_comment_is_extracted(self):
        result = extract(records(("JpegComment", None, self.NOVELAI_JSON)))
        self.assertEqual(result.source, NOVELAI)
        self.assertEqual((result.pos, result.neg), ("synthetic pos", "synthetic neg"))
        self.assertEqual(result.provenance["kind"], "novelai.comment_uc")

    def test_novelai_json_without_prompt_is_detected_but_unextracted(self):
        # 構造確認は通る（設定キー 2 個以上）が prompt が無いので pos は取れない。
        result = extract(records(("JpegComment", None, '{"uc": "synthetic neg", "steps": 28}')))
        self.assertEqual(result.source, NOVELAI)
        self.assertEqual(result.status, "unextracted")
        self.assertIsNone(result.pos)

    def test_non_novelai_json_in_jpeg_comment_is_not_extracted(self):
        result = extract(records(("JpegComment", None, '{"foo": "bar"}')))
        self.assertEqual(result.source, "unknown")
        self.assertIsNone(result.pos)

    def test_single_setting_key_json_in_jpeg_comment_is_not_novelai(self):
        # 既存の判定と同じく設定キーは 2 個以上必要。
        result = extract(records(("JpegComment", None, '{"steps": 20}')))
        self.assertEqual(result.source, "unknown")
        self.assertIsNone(result.pos)

    def test_plain_text_in_jpeg_comment_is_not_novelai(self):
        result = extract(records(("JpegComment", None, "made with some image editor")))
        self.assertEqual(result.source, "unknown")
        self.assertIsNone(result.pos)

    def test_novelai_pack_form_in_jpeg_comment_is_extracted(self):
        body = '{"Comment": "{\\"prompt\\": \\"nested prompt\\", \\"uc\\": \\"nested uc\\"}", "Description": "pack desc"}'
        result = extract(records(("JpegComment", None, body)))
        self.assertEqual(result.source, NOVELAI)
        self.assertEqual((result.pos, result.neg), ("pack desc", "nested uc"))

    def test_comfyui_prompt_json_in_jpeg_comment_is_extracted(self):
        body = json.dumps({
            "1": {"class_type": "KSampler", "inputs": {"positive": ["2", 0], "negative": ["3", 0]}},
            "2": {"class_type": "CLIPTextEncode", "inputs": {"text": "synthetic comfy pos"}},
            "3": {"class_type": "CLIPTextEncode", "inputs": {"text": "synthetic comfy neg"}},
        })
        result = extract(records(("JpegComment", None, body)))
        self.assertEqual(result.source, "comfyui")
        self.assertEqual((result.pos, result.neg), ("synthetic comfy pos", "synthetic comfy neg"))
        self.assertEqual(result.provenance["kind"], "comfyui.prompt")

    def test_comfyui_workflow_json_in_jpeg_comment_is_extracted(self):
        body = json.dumps({
            "nodes": [
                {"id": 1, "type": "CLIPTextEncode", "widgets_values": ["synthetic pos"], "inputs": []},
                {"id": 2, "type": "CLIPTextEncode", "widgets_values": ["synthetic neg"], "inputs": []},
                {"id": 3, "type": "KSampler", "widgets_values": [1, 20, 7.0, "euler", "normal", 1.0],
                 "inputs": [{"name": "positive", "link": 1}, {"name": "negative", "link": 2}]},
            ],
            "links": [[1, 1, 0, 3, 1, "CONDITIONING"], [2, 2, 0, 3, 2, "CONDITIONING"]],
        })
        result = extract(records(("JpegComment", None, body)))
        self.assertEqual(result.source, "comfyui")
        self.assertEqual((result.pos, result.neg), ("synthetic pos", "synthetic neg"))
        self.assertEqual(result.provenance["kind"], "comfyui.workflow")

    def test_swarmui_json_in_jpeg_comment_is_extracted(self):
        body = json.dumps({"sui_image_params": {"prompt": "synthetic sw pos", "negativeprompt": "synthetic sw neg"}})
        result = extract(records(("JpegComment", None, body)))
        self.assertEqual(result.source, SWARMUI)
        self.assertEqual((result.pos, result.neg), ("synthetic sw pos", "synthetic sw neg"))

    def test_novelai_settings_without_pair_falls_through_to_swarmui(self):
        # NovelAI 設定 JSON の構造確認は通るが pair が成立しない場合は、
        # 同じ本文の下位候補（SwarmUI）も収集して採用する。
        body = json.dumps({
            "uc": "", "steps": 20,
            "sui_image_params": {"prompt": "synthetic sw pos", "negativeprompt": "synthetic sw neg"},
        })
        result = extract(records(("JpegComment", None, body)))
        self.assertEqual(result.source, SWARMUI)
        self.assertEqual((result.pos, result.neg), ("synthetic sw pos", "synthetic sw neg"))

    def test_comfyui_candidate_failure_falls_through_to_swarmui(self):
        # ComfyUI 候補が抽出できない場合も、同じ本文の下位候補を落とさない。
        body = json.dumps({
            "prompt": {"1": {"class_type": "Mystery", "inputs": {}}},
            "sui_image_params": {"prompt": "synthetic sw pos", "negativeprompt": "synthetic sw neg"},
        })
        result = extract(records(("JpegComment", None, body)))
        self.assertEqual(result.source, SWARMUI)
        self.assertEqual((result.pos, result.neg), ("synthetic sw pos", "synthetic sw neg"))

    def test_empty_workflow_json_in_jpeg_comment_does_not_block_description(self):
        for nodes in ([], [1, "x"], [{"id": 1}]):
            body = json.dumps({"nodes": nodes, "links": []})
            result = extract(records(
                ("JpegComment", None, body),
                ("PngText", "Description", "synthetic description"),
            ))
            self.assertEqual(result.source, UNKNOWN)
            self.assertEqual(result.pos, "synthetic description", repr(nodes))
            self.assertEqual(result.provenance["kind"], "unknown.description")

    def test_generic_json_in_jpeg_comment_is_not_detected(self):
        for body in ('{"foo": "bar", "n": 1}', '{"prompt": "text not a graph"}', "{not json"):
            result = extract(records(("JpegComment", None, body)))
            self.assertEqual(result.source, "unknown", body)
            self.assertEqual(result.status, "unextracted")

    def test_a1111_marked_jpeg_comment_keeps_a1111(self):
        result = extract(records(("JpegComment", None, "p\nNegative prompt: n\nSteps: 1")))
        self.assertEqual(result.source, A1111)
        self.assertEqual((result.pos, result.neg), ("p", "n"))

    def test_pack_form_is_used_when_top_level_prompt_is_empty(self):
        # トップの prompt が空で pair にならない場合は、パック形式へフォールスルー。
        body = ('{"prompt":"","uc":"top","Comment":"{\\"prompt\\":\\"nested\\",'
                '\\"uc\\":\\"n\\"}","Description":"desc"}')
        result = extract(records(("JpegComment", None, body)))
        self.assertEqual(result.source, NOVELAI)
        self.assertEqual((result.pos, result.neg), ("desc", "n"))

    def test_deeply_nested_json_does_not_raise(self):
        # REQ-L4: 解析できない本文で例外を投げない（深いネストの RecursionError も含む）。
        body = '{"prompt":"p","uc":"n","steps":1,"x":' + "[" * 10000 + "]" * 10000 + "}"
        result = extract(records(("JpegComment", None, body)))
        self.assertEqual(result.status, "unextracted")
        self.assertIsNone(result.pos)

    def test_deeply_nested_json_in_png_comment_and_prompt_does_not_raise(self):
        deep = "[" * 10000 + "]" * 10000
        for source, keyword, body in (
            ("PngText", "Comment", '{"prompt":"p","uc":"n","steps":1,"x":' + deep + "}"),
            ("PngText", "prompt", '{"1":{"class_type":"KSampler","inputs":{"positive":' + deep + "}}}"),
        ):
            result = extract(records((source, keyword, body)))
            self.assertEqual(result.status, "unextracted")
            self.assertIsNone(result.pos)

    def test_non_finite_number_is_rejected(self):
        # serde_json と同じ境界（1e999 は有限でないので解析できない）。
        result = extract(records(("JpegComment", None, '{"steps": 1e999, "scale": 1}')))
        self.assertEqual(result.source, "unknown")
        self.assertIsNone(result.pos)

    def test_lone_surrogate_is_rejected(self):
        result = extract(records(("JpegComment", None, '{"prompt":"\\ud800","uc":"n"}')))
        self.assertEqual(result.source, "unknown")
        self.assertIsNone(result.pos)

    def test_non_json_whitespace_prefix_is_rejected(self):
        # JSON の空白（space/tab/CR/LF）以外を先頭に許さない（serde_json と同じ境界）。
        result = extract(records((
            "JpegComment", None,
            '\x1c{"prompt":"p","uc":"n","steps":1,"seed":2}',
        )))
        self.assertEqual(result.source, "unknown")
        self.assertIsNone(result.pos)

    def test_unicode_whitespace_prefix_and_trailing_are_rejected(self):
        body = '{"prompt":"p","uc":"n","steps":1,"seed":2}'
        for text in ("\u00a0" + body, "\u3000" + body, body + "\u00a0",
                     body + "\u3000", body + "\x0b"):
            result = extract(records(("JpegComment", None, text)))
            self.assertEqual(result.source, "unknown", repr(text[:2]))
            self.assertIsNone(result.pos)
        # 末尾の JSON 空白（space）は許容される。
        ok = extract(records(("JpegComment", None, body + " ")))
        self.assertEqual((ok.source, ok.pos), (NOVELAI, "p"))

    def test_unicode_whitespace_prefix_on_prompt_path_is_unextracted(self):
        # graph 経路では source は comfyui（生成元は判定できる）、pos は取れない。
        result = extract(records((
            "PngText", "prompt",
            "\u00a0" + '{"1":{"class_type":"KSampler","inputs":{}}}',
        )))
        self.assertEqual(result.source, "comfyui")
        self.assertEqual(result.status, "unextracted")

    def test_json_depth_boundary_matches_serde(self):
        # serde_json の上限（コンテナ 127 段）に合わせる。root object + 配列 d 段。
        def body(depth):
            return ('{"prompt":"p","uc":"n","steps":1,"x":'
                    + "[" * depth + "]" * depth + "}")
        accepted = extract(records(("JpegComment", None, body(126))))
        self.assertEqual((accepted.source, accepted.status), (NOVELAI, "extracted"))
        rejected = extract(records(("JpegComment", None, body(127))))
        self.assertEqual((rejected.source, rejected.status), ("unknown", "unextracted"))

    def test_integer_range_boundary_matches_serde(self):
        # f64 で有限に収まらない整数は拒否（10^400）。収まる整数（10^22）は受理。
        huge = '{"prompt":"p","uc":"n","steps":1,"seed":1' + "0" * 400 + "}"
        r1 = extract(records(("JpegComment", None, huge)))
        self.assertEqual((r1.source, r1.status), ("unknown", "unextracted"))
        ok = "{\"prompt\":\"p\",\"uc\":\"n\",\"steps\":1,\"seed\":10000000000000000000000}"
        r2 = extract(records(("JpegComment", None, ok)))
        self.assertEqual((r2.source, r2.pos), (NOVELAI, "p"))


if __name__ == "__main__":
    unittest.main()
