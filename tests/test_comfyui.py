"""ComfyUI のグラフ辿り（REQ-L7〜REQ-L11）のテスト。"""

import json
import unittest

from prompt_extract import Record, extract
from prompt_extract.graph import normalize
from prompt_extract.resolver import Resolver


def api_graph(**nodes):
    return json.dumps(nodes, ensure_ascii=False)


def prompt_record(body):
    return [Record(source="PngText", keyword="prompt", body=body)]


def workflow_record(body):
    return [Record(source="PngText", keyword="workflow", body=body)]


def clip(node_id, text, *, clip=("4", 1)):
    return (node_id, {"class_type": "CLIPTextEncode",
                      "inputs": {"text": text, "clip": list(clip)}})


def sampler(node_id, positive, negative, **extra):
    inputs = {"seed": 1, "steps": 20, "cfg": 7.0, "sampler_name": "euler",
              "scheduler": "normal", "denoise": 1.0,
              "model": ["4", 0], "positive": positive, "negative": negative,
              "latent_image": ["5", 0]}
    inputs.update(extra)
    return (node_id, {"class_type": "KSampler", "inputs": inputs})


def graph(*pairs):
    return dict(pairs)


class ApiFormatTest(unittest.TestCase):
    def test_literal_prompts(self):
        body = api_graph(**graph(clip("7", "pos"), clip("8", "neg"), sampler("6", ["7", 0], ["8", 0])))
        result = extract(prompt_record(body))
        self.assertEqual(result.source, "comfyui")
        self.assertEqual((result.pos, result.neg), ("pos", "neg"))
        self.assertEqual(result.provenance, {"kind": "comfyui.prompt"})
        self.assertEqual(result.unconnected_texts, [])

    def test_no_normalization(self):
        body = api_graph(**graph(
            clip("7", "  pos ,, tag  \n"),
            clip("8", " (neg:1.2),,x "),
            sampler("6", ["7", 0], ["8", 0]),
        ))
        result = extract(prompt_record(body))
        self.assertEqual(result.pos, "  pos ,, tag  \n")
        self.assertEqual(result.neg, " (neg:1.2),,x ")

    def test_wrapper_prompt_is_unwrapped(self):
        inner = graph(clip("7", "pos"), clip("8", "neg"), sampler("6", ["7", 0], ["8", 0]))
        body = json.dumps({"prompt": inner, "workflow": {"nodes": []}})
        result = extract(prompt_record(body))
        self.assertEqual(result.pos, "pos")

    def test_positive_only(self):
        node = sampler("6", ["7", 0], ["8", 0])
        body = api_graph(**graph(clip("7", "pos"), clip("8", ""), node))
        result = extract(prompt_record(body))
        self.assertEqual(result.status, "extracted")
        self.assertEqual(result.neg, "")

    def test_broken_json_is_not_extracted(self):
        result = extract(prompt_record("{not json"))
        self.assertEqual(result.source, "comfyui")
        self.assertEqual(result.status, "unextracted")
        self.assertEqual(result.provenance["reason"], "unparsable")

    def test_non_standard_json_constants_are_rejected(self):
        # serde_json は NaN / Infinity を拒否する。実サンプルにも
        # Python の json.dumps が書いた bare NaN が現れる。
        body = api_graph(**graph(
            clip("7", "pos"), clip("8", "neg"),
            ("6", {"class_type": "KSampler",
                   "inputs": {"positive": ["7", 0], "negative": ["8", 0], "steps": float("nan")}}),
        )).replace("NaN", "NaN")
        result = extract(prompt_record(body))
        self.assertEqual(result.status, "unextracted")
        self.assertEqual(result.provenance["reason"], "unparsable")

    def test_nan_prompt_falls_back_to_parameters(self):
        body = '{"1": {"class_type": "KSampler", "inputs": {"steps": NaN}}}'
        result = extract([
            Record(source="PngText", keyword="prompt", body=body),
            Record(source="PngText", keyword="parameters",
                   body="pos text\nNegative prompt: neg text\nSteps: 20"),
        ])
        self.assertEqual(result.provenance, {"kind": "comfyui.parameters_fallback"})
        self.assertEqual((result.pos, result.neg), ("pos text", "neg text"))

    def test_unknown_node_stops_traversal(self):
        body = api_graph(**graph(
            clip("7", "pos"), clip("8", "neg"),
            ("9", {"class_type": "Mystery Loader", "inputs": {"positive": ["7", 0], "negative": ["8", 0]}}),
            sampler("6", ["9", 1], ["9", 2]),
        ))
        result = extract(prompt_record(body))
        self.assertEqual(result.status, "unextracted")
        self.assertEqual(result.provenance["reason"], "no_text")
        self.assertEqual(sorted(result.unconnected_texts), ["neg", "pos"])

    def test_conditioning_concat_joins_inputs_in_order(self):
        # D-15: 両入力が同じ役割に解決できれば、入力順に連結して採用する。
        body = api_graph(**graph(
            clip("7", "first"), clip("8", "second"),
            ("9", {"class_type": "ConditioningConcat",
                   "inputs": {"conditioning_to": ["7", 0], "conditioning_from": ["8", 0]}}),
            sampler("6", ["9", 0], ["9", 0]),
        ))
        result = extract(prompt_record(body))
        self.assertEqual(result.pos, "firstsecond")
        self.assertEqual(result.neg, "firstsecond")

    def test_conditioning_combine_adopts_same_role(self):
        body = api_graph(**graph(
            clip("7", "a"), clip("8", "b"),
            ("9", {"class_type": "ConditioningCombine",
                   "inputs": {"conditioning_1": ["7", 0], "conditioning_2": ["8", 0]}}),
            sampler("6", ["9", 0], ["9", 0]),
        ))
        result = extract(prompt_record(body))
        self.assertEqual(result.pos, "ab")
        self.assertEqual(result.neg, "ab")

    def test_conditioning_combine_rejects_mixed_roles(self):
        # 片方が neg 側の出力（LTXVConditioning の slot 1）なら、pos として解決
        # できないため未抽出（役割の混在）。
        body = api_graph(**graph(
            clip("7", "pos"), clip("8", "neg"),
            ("9", {"class_type": "LTXVConditioning",
                   "inputs": {"positive": ["7", 0], "negative": ["8", 0]}}),
            ("10", {"class_type": "ConditioningCombine",
                    "inputs": {"conditioning_1": ["7", 0], "conditioning_2": ["9", 1]}}),
            sampler("6", ["10", 0], ["10", 0]),
        ))
        result = extract(prompt_record(body))
        self.assertEqual(result.status, "unextracted")
        self.assertEqual(result.provenance["reason"], "no_text")

    def test_conditioning_combine_with_unresolved_input_is_unextracted(self):
        body = api_graph(**graph(
            clip("7", "a"),
            ("8", {"class_type": "Mystery Loader", "inputs": {}}),
            ("9", {"class_type": "ConditioningCombine",
                   "inputs": {"conditioning_1": ["7", 0], "conditioning_2": ["8", 0]}}),
            sampler("6", ["9", 0], ["9", 0]),
        ))
        result = extract(prompt_record(body))
        self.assertEqual(result.status, "unextracted")

    def test_conditioning_combine_with_missing_input_is_unextracted(self):
        # conditioning_1/2 は必須。片方欠けは未解決として扱う。
        body = api_graph(**graph(
            clip("7", "a"),
            ("9", {"class_type": "ConditioningCombine",
                   "inputs": {"conditioning_1": ["7", 0]}}),
            sampler("6", ["9", 0], ["9", 0]),
        ))
        result = extract(prompt_record(body))
        self.assertEqual(result.status, "unextracted")

    def test_impact_concat_conditionings_joins_in_numeric_order(self):
        body = api_graph(**graph(
            clip("7", "one"), clip("8", "two"), clip("9", "three"),
            ("10", {"class_type": "ImpactConcatConditionings",
                    "inputs": {"conditioning2": ["8", 0], "conditioning10": ["9", 0],
                               "conditioning1": ["7", 0]}}),
            sampler("6", ["10", 0], ["10", 0]),
        ))
        result = extract(prompt_record(body))
        # 番号順（1,2,10）に連結する（文字列順ではない）。
        self.assertEqual(result.pos, "onetwothree")

    def test_concat_with_one_empty_encoder_uses_the_other(self):
        # D-16: 片方が text="" の CLIPTextEncode なら空テキストとして連結する。
        body = api_graph(**graph(
            clip("7", ""), clip("8", "kept text"),
            ("9", {"class_type": "ConditioningConcat",
                   "inputs": {"conditioning_to": ["7", 0], "conditioning_from": ["8", 0]}}),
            sampler("6", ["9", 0], ["9", 0]),
        ))
        result = extract(prompt_record(body))
        self.assertEqual(result.pos, "kept text")

    def test_concat_with_both_empty_encoders_is_unextracted(self):
        body = api_graph(**graph(
            clip("7", ""), clip("8", ""),
            ("9", {"class_type": "ConditioningConcat",
                   "inputs": {"conditioning_to": ["7", 0], "conditioning_from": ["8", 0]}}),
            sampler("6", ["9", 0], ["9", 0]),
        ))
        result = extract(prompt_record(body))
        self.assertEqual(result.status, "unextracted")
        self.assertEqual(result.provenance["reason"], "no_text")

    def test_empty_encoder_directly_on_anchor_stays_unextracted(self):
        # D-16 は連結の内側だけ。アンカー直結の空エンコーダは D-2 のまま。
        body = api_graph(**graph(
            clip("7", ""), clip("8", "neg"),
            sampler("6", ["7", 0], ["8", 0]),
        ))
        result = extract(prompt_record(body))
        self.assertEqual(result.status, "unextracted")

    def test_conditioning_average_stays_undecided(self):
        # D-15 の対象は Concat／ImpactConcat／Combine の 3 つだけ。
        body = api_graph(**graph(
            clip("7", "a"), clip("8", "b"),
            ("9", {"class_type": "ConditioningAverage",
                   "inputs": {"conditioning_to": ["7", 0], "conditioning_from": ["8", 0],
                              "conditioning_to_strength": 0.5}}),
            sampler("6", ["9", 0], ["9", 0]),
        ))
        result = extract(prompt_record(body))
        self.assertEqual(result.status, "unextracted")

    def test_relay_node_keeps_role(self):
        body = api_graph(**graph(
            clip("7", "pos"), clip("8", "neg"),
            ("9", {"class_type": "ConditioningSetArea",
                   "inputs": {"conditioning": ["7", 0], "width": 64, "height": 64, "x": 0, "y": 0,
                              "strength": 1.0}}),
            ("10", {"class_type": "ConditioningSetTimestepRange",
                    "inputs": {"conditioning": ["8", 0], "start": 0.0, "end": 1.0}}),
            sampler("6", ["9", 0], ["10", 0]),
        ))
        result = extract(prompt_record(body))
        self.assertEqual((result.pos, result.neg), ("pos", "neg"))

    def test_relay_ports_use_output_slot_role(self):
        body = api_graph(**graph(
            clip("7", "pos"), clip("8", "neg"),
            ("9", {"class_type": "LTXVConditioning",
                   "inputs": {"positive": ["7", 0], "negative": ["8", 0], "frame_rate": 25.0}}),
            sampler("6", ["9", 0], ["9", 1]),
        ))
        result = extract(prompt_record(body))
        self.assertEqual((result.pos, result.neg), ("pos", "neg"))

    def test_relay_ports_wrong_slot_is_not_used(self):
        # 負側の出力（slot 1）を pos に繋いでも、役割が違うので採用しない。
        body = api_graph(**graph(
            clip("7", "pos"), clip("8", "neg"),
            ("9", {"class_type": "LTXVConditioning",
                   "inputs": {"positive": ["7", 0], "negative": ["8", 0], "frame_rate": 25.0}}),
            sampler("6", ["9", 1], ["9", 0]),
        ))
        result = extract(prompt_record(body))
        self.assertEqual(result.status, "unextracted")
        self.assertEqual(result.provenance["reason"], "no_text")

    def test_text_node_in_conditioning_position(self):
        body = api_graph(**graph(
            ("11", {"class_type": "PrimitiveString", "inputs": {"value": "draft text"}}),
            clip("7", "pos"), clip("8", "neg"), sampler("6", ["7", 0], ["11", 0]),
        ))
        result = extract(prompt_record(body))
        self.assertEqual((result.pos, result.neg), ("pos", "draft text"))

    def test_text_link_inside_encoder(self):
        body = api_graph(**graph(
            ("11", {"class_type": "Text Multiline", "inputs": {"text": "linked pos"}}),
            clip("7", ["11", 0]), clip("8", "neg"), sampler("6", ["7", 0], ["8", 0]),
        ))
        result = extract(prompt_record(body))
        self.assertEqual(result.pos, "linked pos")

    def test_concat_uses_declared_delimiter(self):
        body = api_graph(**graph(
            ("11", {"class_type": "Text Multiline", "inputs": {"text": "a"}}),
            ("12", {"class_type": "Text Multiline", "inputs": {"text": "b"}}),
            ("13", {"class_type": "StringConcatenate",
                    "inputs": {"string_a": ["11", 0], "string_b": ["12", 0], "delimiter": " | "}}),
            clip("7", ["13", 0]), clip("8", "neg"), sampler("6", ["7", 0], ["8", 0]),
        ))
        result = extract(prompt_record(body))
        self.assertEqual(result.pos, "a | b")

    def test_concat_with_unresolved_part_stays_unresolved(self):
        body = api_graph(**graph(
            ("11", {"class_type": "Text Multiline", "inputs": {"text": "a"}}),
            ("12", {"class_type": "Mystery Text", "inputs": {"text": "b"}}),
            ("13", {"class_type": "StringConcatenate",
                    "inputs": {"string_a": ["11", 0], "string_b": ["12", 0], "delimiter": " | "}}),
            clip("7", ["13", 0]), clip("8", "neg"), sampler("6", ["7", 0], ["8", 0]),
        ))
        result = extract(prompt_record(body))
        self.assertEqual(result.status, "unextracted")

    def test_multiple_encoders_with_distinct_fields_are_not_combined(self):
        # text_g と text_l が異なる SDXL エンコーダは、1本の文字列に決めない。
        body = api_graph(**graph(
            ("7", {"class_type": "CLIPTextEncodeSDXL",
                   "inputs": {"text_g": "global", "text_l": "local"}}),
            ("8", {"class_type": "CLIPTextEncodeSDXL",
                   "inputs": {"text_g": "bad", "text_l": "bad"}}),
            sampler("6", ["7", 0], ["8", 0]),
        ))
        result = extract(prompt_record(body))
        self.assertEqual(result.status, "unextracted")
        self.assertIn("global", result.unconnected_texts)

    def test_multiple_encoders_with_identical_fields(self):
        body = api_graph(**graph(
            ("7", {"class_type": "CLIPTextEncodeSDXL", "inputs": {"text_g": "same", "text_l": "same"}}),
            ("8", {"class_type": "CLIPTextEncodeSDXL", "inputs": {"text_g": "bad", "text_l": "bad"}}),
            sampler("6", ["7", 0], ["8", 0]),
        ))
        result = extract(prompt_record(body))
        self.assertEqual((result.pos, result.neg), ("same", "bad"))

    def test_wildcard_prefers_populated_text(self):
        body = api_graph(**graph(
            ("11", {"class_type": "ImpactWildcardProcessor",
                    "inputs": {"wildcard_text": "__a__", "populated_text": "artist_a, 1girl"}}),
            clip("7", ["11", 0]), clip("8", "neg"), sampler("6", ["7", 0], ["8", 0]),
        ))
        result = extract(prompt_record(body))
        self.assertEqual(result.pos, "artist_a, 1girl")

    def test_external_node_is_not_resolved(self):
        body = api_graph(**graph(
            ("11", {"class_type": "SDPromptReader", "inputs": {"image": ["12", 0]}}),
            clip("7", ["11", 0]), clip("8", "neg"), sampler("6", ["7", 0], ["8", 0]),
        ))
        result = extract(prompt_record(body))
        self.assertEqual(result.status, "unextracted")


class RealNodeTest(unittest.TestCase):
    """実サンプルで裏取りしたノード。"""

    def test_ksampler_inspire_is_an_anchor(self):
        body = api_graph(**graph(
            clip("7", "pos"), clip("8", "neg"),
            ("6", {"class_type": "KSampler //Inspire",
                   "inputs": {"positive": ["7", 0], "negative": ["8", 0], "steps": 16}}),
        ))
        result = extract(prompt_record(body))
        self.assertEqual((result.pos, result.neg), ("pos", "neg"))

    def test_cr_combine_prompt_joins_parts(self):
        body = api_graph(**graph(
            ("1", {"class_type": "DF_Text_Box", "inputs": {"Text": "a"}}),
            ("2", {"class_type": "DF_Text_Box", "inputs": {"Text": "b"}}),
            ("3", {"class_type": "CR Combine Prompt",
                   "inputs": {"part1": ["1", 0], "part2": ["2", 0],
                              "part3": "", "part4": "", "separator": ","}}),
            clip("7", ["3", 0]), clip("8", "neg"),
            sampler("6", ["7", 0], ["8", 0]),
        ))
        result = extract(prompt_record(body))
        # D-17: 空パーツも区切り込みで連結する（ソースは part1+sep+part2+sep+part3+sep+part4）。
        self.assertEqual(result.pos, "a,b,,")

    def test_cr_combine_prompt_with_unconnected_part_is_unextracted(self):
        body = api_graph(**graph(
            ("1", {"class_type": "DF_Text_Box", "inputs": {"Text": "a"}}),
            ("3", {"class_type": "CR Combine Prompt",
                   "inputs": {"part1": ["1", 0], "part2": "b", "separator": ","}}),
            clip("7", ["3", 0]), clip("8", "neg"),
            sampler("6", ["7", 0], ["8", 0]),
        ))
        result = extract(prompt_record(body))
        self.assertEqual(result.status, "unextracted")

    def test_cr_text_concatenate_keeps_empty_part(self):
        body = api_graph(**graph(
            ("3", {"class_type": "CR Text Concatenate",
                   "inputs": {"text1": "a", "text2": "", "separator": " | "}}),
            clip("7", ["3", 0]), clip("8", "neg"),
            sampler("6", ["7", 0], ["8", 0]),
        ))
        result = extract(prompt_record(body))
        self.assertEqual(result.pos, "a | ")

    def test_cr_text_concatenate_ui_widget_order(self):
        # D-19: UI 形式で widgets_values が [text1, text2, separator] の順なら、
        # その配列順を連結順として採用する。
        workflow = {
            "nodes": [
                {"id": 1, "type": "CR Text Concatenate",
                 "widgets_values": ["first", "second", " | "], "inputs": []},
                {"id": 2, "type": "CLIPTextEncode", "widgets_values": [""],
                 "inputs": [{"name": "text", "link": 1}]},
                {"id": 3, "type": "CLIPTextEncode", "widgets_values": ["neg"], "inputs": []},
                {"id": 4, "type": "KSampler", "widgets_values": [1, 20, 7.0, "euler", "normal", 1.0],
                 "inputs": [{"name": "positive", "link": 2}, {"name": "negative", "link": 3}]},
            ],
            "links": [[1, 1, 0, 2, 0, "STRING"], [2, 2, 0, 4, 1, "CONDITIONING"],
                      [3, 3, 0, 4, 2, "CONDITIONING"]],
        }
        result = extract(workflow_record(json.dumps(workflow)))
        self.assertEqual(result.pos, "first | second")
        self.assertEqual(result.neg, "neg")

    def test_cr_text_concatenate_with_unconnected_part_is_unextracted(self):
        body = api_graph(**graph(
            ("3", {"class_type": "CR Text Concatenate",
                   "inputs": {"text1": "a", "separator": " | "}}),
            clip("7", ["3", 0]), clip("8", "neg"),
            sampler("6", ["7", 0], ["8", 0]),
        ))
        result = extract(prompt_record(body))
        self.assertEqual(result.status, "unextracted")

    def test_weilin_negative_is_text_with_consumer_role(self):
        body = api_graph(**graph(
            ("1", {"class_type": "WeiLinComfyUIPromptAllInOneNeg",
                   "inputs": {"negative": "bad hands", "打开可视化PromptUI": ""}}),
            clip("7", "pos"),
            sampler("6", ["7", 0], ["1", 0]),
        ))
        result = extract(prompt_record(body))
        self.assertEqual((result.pos, result.neg), ("pos", "bad hands"))

    def test_empty_populated_text_is_a_determined_empty_string(self):
        body = api_graph(**graph(
            ("1", {"class_type": "ImpactWildcardProcessor",
                   "inputs": {"wildcard_text": "", "populated_text": ""}}),
            ("2", {"class_type": "Text Concatenate (JPS)",
                   "inputs": {"delimiter": "comma", "text1": ["1", 0]}}),
            ("3", {"class_type": "Text Prompt (JPS)", "inputs": {"text": "pos"}}),
            ("4", {"class_type": "Text Concatenate (JPS)",
                   "inputs": {"delimiter": "comma", "text1": ["3", 0], "text2": ["2", 0]}}),
            clip("7", ["4", 0]), clip("8", "neg"),
            sampler("6", ["7", 0], ["8", 0]),
        ))
        result = extract(prompt_record(body))
        # 空の Wildcard は空文字列として確定し、連結は "pos" だけになる。
        self.assertEqual(result.pos, "pos")

    def test_unresolved_part_keeps_concat_unresolved(self):
        body = api_graph(**graph(
            ("1", {"class_type": "Mystery Text", "inputs": {"text": "x"}}),
            ("2", {"class_type": "Text Concatenate (JPS)",
                   "inputs": {"delimiter": "comma", "text1": ["1", 0]}}),
            clip("7", ["2", 0]), clip("8", "neg"),
            sampler("6", ["7", 0], ["8", 0]),
        ))
        result = extract(prompt_record(body))
        self.assertEqual(result.status, "unextracted")


class EmptyDelimiterTest(unittest.TestCase):
    def test_explicit_empty_delimiter_links_and_literals_are_used(self):
        base = {
            "1": {"class_type": "StringConstant", "inputs": {"string": ""}},
            "2": {"class_type": "StringConstant", "inputs": {"string": "a"}},
            "3": {"class_type": "StringConstant", "inputs": {"string": "b"}},
            "5": {"class_type": "CLIPTextEncode", "inputs": {"text": ["4", 0]}},
            "6": {"class_type": "CLIPTextEncode", "inputs": {"text": "n"}},
            "7": {"class_type": "KSampler", "inputs": {"positive": ["5", 0], "negative": ["6", 0]}},
        }
        # JoinStrings: 空文字列のリンク／リテラルとも空区切り（既定の " " に落ちない）。
        for delimiter in (["1", 0], ""):
            graph = dict(base)
            graph["4"] = {"class_type": "JoinStrings",
                          "inputs": {"string1": ["2", 0], "string2": ["3", 0], "delimiter": delimiter}}
            result = extract(prompt_record(json.dumps(graph)))
            self.assertEqual(result.pos, "ab", repr(delimiter))
        # Text Concatenate (JPS): 空リテラルは空区切り。
        graph = dict(base)
        graph["4"] = {"class_type": "Text Concatenate (JPS)",
                      "inputs": {"text1": ["2", 0], "text2": ["3", 0], "delimiter": ""}}
        result = extract(prompt_record(json.dumps(graph)))
        self.assertEqual(result.pos, "ab")

    def test_missing_delimiter_uses_default(self):
        graph = {
            "2": {"class_type": "StringConstant", "inputs": {"string": "a"}},
            "3": {"class_type": "StringConstant", "inputs": {"string": "b"}},
            "4": {"class_type": "JoinStrings", "inputs": {"string1": ["2", 0], "string2": ["3", 0]}},
            "5": {"class_type": "CLIPTextEncode", "inputs": {"text": ["4", 0]}},
            "7": {"class_type": "KSampler", "inputs": {"positive": ["5", 0]}},
        }
        result = extract(prompt_record(json.dumps(graph)))
        self.assertEqual(result.pos, "a b")


class SharedDagTest(unittest.TestCase):
    def test_shared_dag_is_memoized(self):
        # 未解決の葉を持つ菱形 30 段。メモ化がないと 2^30 回の評価になる。
        depth = 30
        graph = {"0": {"class_type": "Mystery", "inputs": {}}}
        for i in range(1, depth + 1):
            graph[str(i)] = {"class_type": "StringConcatenate",
                             "inputs": {"string_a": [str(i - 1), 0], "string_b": [str(i - 1), 0], "delimiter": ","}}
        graph["a"] = {"class_type": "CLIPTextEncode", "inputs": {"text": [str(depth), 0]}}
        graph["b"] = {"class_type": "CLIPTextEncode", "inputs": {"text": "neg"}}
        graph["c"] = {"class_type": "KSampler", "inputs": {"positive": ["a", 0], "negative": ["b", 0]}}
        import time
        started = time.time()
        result = extract(prompt_record(json.dumps(graph)))
        self.assertLess(time.time() - started, 2.0)
        self.assertEqual(result.status, "unextracted")

    def test_memoization_survives_depth_limit_with_count(self):
        # 深さ上限を超える共有 DAG でもメモが効く（無効化されると 2^70 回の評価）。
        depth = 70
        graph = {"0": {"class_type": "Mystery", "inputs": {}}}
        for i in range(1, depth + 1):
            graph[str(i)] = {"class_type": "StringConcatenate",
                             "inputs": {"string_a": [str(i - 1), 0], "string_b": [str(i - 1), 0],
                                        "delimiter": ","}}
        graph["a"] = {"class_type": "CLIPTextEncode", "inputs": {"text": [str(depth), 0]}}
        graph["c"] = {"class_type": "KSampler", "inputs": {"positive": ["a", 0]}}
        compiled = normalize("prompt", json.dumps(graph))

        class CountingResolver(Resolver):
            def __init__(self, g):
                super().__init__(g)
                self.calls = 0

            def _text_node(self, node_id, slot, depth):
                self.calls += 1
                return super()._text_node(node_id, slot, depth)

        resolver = CountingResolver(compiled)
        result = resolver.resolve()
        self.assertFalse(result.extracted)
        # 未接続テキストの回収で各ノードを深さ 0 から引き直すぶんは O(depth^2)。
        self.assertLessEqual(resolver.calls, depth * depth + 2 * depth + 16)

    def test_memoized_dag_keeps_semantics(self):
        graph = {"0": {"class_type": "PrimitiveString", "inputs": {"value": "x"}}}
        for i in range(1, 4):
            graph[str(i)] = {"class_type": "StringConcatenate",
                             "inputs": {"string_a": [str(i - 1), 0], "string_b": [str(i - 1), 0], "delimiter": "|"}}
        graph["a"] = {"class_type": "CLIPTextEncode", "inputs": {"text": ["3", 0]}}
        graph["c"] = {"class_type": "KSampler", "inputs": {"positive": ["a", 0]}}
        expected = "x"
        for _ in range(3):
            expected = expected + "|" + expected
        self.assertEqual(extract(prompt_record(json.dumps(graph))).pos, expected)


class EncoderPortsDepthTest(unittest.TestCase):
    def test_deep_encoder_ports_chain_hits_depth_limit(self):
        # Efficient Loader（EncoderPorts）を 70 段つなぐと深さ上限で未抽出になる
        # （Python も Rust と同じく深さを引き継ぐ）。
        graph = {}
        count = 70
        for i in range(count):
            node = {"class_type": "Efficient Loader",
                    "inputs": {"positive": "base text" if i == count - 1 else [str(i + 1), 1]}}
            graph[str(i)] = node
        graph["s"] = {"class_type": "KSampler", "inputs": {"positive": ["0", 1], "negative": ["1", 2]}}
        result = extract(prompt_record(json.dumps(graph)))
        self.assertEqual(result.status, "unextracted")


class DepthBoundaryTest(unittest.TestCase):
    @staticmethod
    def encoder_ports_chain(count: int) -> str:
        graph = {}
        for i in range(count):
            positive = "base text" if i == count - 1 else [str(i + 1), 1]
            graph[str(i)] = {"class_type": "Efficient Loader", "inputs": {"positive": positive}}
        graph["s"] = {"class_type": "KSampler", "inputs": {"positive": ["0", 1]}}
        return json.dumps(graph)

    def test_depth_65_is_resolved_and_66_is_unextracted(self):
        # 深さ上限は 64（depth > 64 で打ち切り）。65 段目まで解決できる。
        ok = extract(prompt_record(self.encoder_ports_chain(65)))
        self.assertEqual((ok.status, ok.pos), ("extracted", "base text"))
        over = extract(prompt_record(self.encoder_ports_chain(66)))
        self.assertEqual(over.status, "unextracted")


class GraphStripTest(unittest.TestCase):
    def test_trailing_non_json_whitespace_on_graph_path_is_rejected(self):
        body = json.dumps({
            "1": {"class_type": "KSampler", "inputs": {"positive": ["2", 0]}},
            "2": {"class_type": "CLIPTextEncode", "inputs": {"text": "pos"}},
        })
        for suffix in ("\u00a0", "\u3000", "\x1c"):
            self.assertIsNone(normalize("prompt", body + suffix), repr(suffix))
            result = extract(prompt_record(body + suffix))
            self.assertEqual(result.source, "comfyui")
            self.assertEqual(result.status, "unextracted")
            self.assertEqual(result.provenance["reason"], "unparsable")
        # 末尾の JSON 空白は許容される。
        self.assertIsNotNone(normalize("prompt", body + " "))


class WorkflowDetectionTest(unittest.TestCase):
    def test_workflow_non_json_reports_workflow_kind(self):
        result = extract(workflow_record("not json"))
        self.assertEqual(result.source, "comfyui")
        self.assertEqual(result.provenance, {"kind": "comfyui.workflow", "reason": "unparsable"})

    def test_workflow_non_graph_json_is_not_detected(self):
        for body in ({"foo": 1}, {"nodes": [], "links": []},
                     {"nodes": [1, "x"], "links": []},
                     {"nodes": [{"id": 1}], "links": []},
                     {"nodes": [{"type": "KSampler"}], "links": []}):
            result = extract(workflow_record(json.dumps(body)) + [
                Record(source="PngText", keyword="Description", body="synthetic description"),
            ])
            self.assertEqual(result.source, "unknown", repr(body))
            self.assertEqual(result.pos, "synthetic description")
            self.assertEqual(result.provenance["kind"], "unknown.description")

    def test_workflow_with_node_like_element_is_candidate(self):
        body = json.dumps({"nodes": [{"id": 1, "type": "KSampler"}], "links": []})
        result = extract(workflow_record(body) + [
            Record(source="PngText", keyword="Description", body="synthetic description"),
        ])
        self.assertEqual(result.source, "comfyui")
        self.assertEqual(result.status, "unextracted")
        self.assertEqual(result.provenance["kind"], "comfyui.workflow")
        self.assertIsNone(result.pos)


class CyclicGraphTest(unittest.TestCase):
    def test_cyclic_delimiter_links_do_not_raise(self):
        # 連結ノード 2 個が区切り入力を指し合う循環。深さの上限が効き、未解決になる。
        graph = {
            "1": {"class_type": "StringConcatenate",
                  "inputs": {"string_a": "a", "string_b": "b", "delimiter": ["2", 0]}},
            "2": {"class_type": "StringConcatenate",
                  "inputs": {"string_a": "c", "string_b": "d", "delimiter": ["1", 0]}},
        }
        result = extract(prompt_record(json.dumps(graph)))
        self.assertEqual(result.status, "unextracted")
        self.assertIsNone(result.pos)

    def test_cyclic_delimiter_on_anchor_path_is_unextracted(self):
        graph = {
            "1": {"class_type": "StringConcatenate",
                  "inputs": {"string_a": "a", "string_b": "b", "delimiter": ["2", 0]}},
            "2": {"class_type": "StringConcatenate",
                  "inputs": {"string_a": "c", "string_b": "d", "delimiter": ["1", 0]}},
            "3": {"class_type": "CLIPTextEncode", "inputs": {"text": ["1", 0]}},
            "4": {"class_type": "CLIPTextEncode", "inputs": {"text": "neg"}},
            "5": {"class_type": "KSampler", "inputs": {"positive": ["3", 0], "negative": ["4", 0]}},
        }
        result = extract(prompt_record(json.dumps(graph)))
        self.assertEqual(result.status, "unextracted")
        self.assertIsNone(result.pos)

    def test_unresolved_delimiter_link_makes_concat_unresolved(self):
        graph = {
            "1": {"class_type": "StringConcatenate",
                  "inputs": {"string_a": "a", "string_b": "b", "delimiter": ["9", 0]}},
            "9": {"class_type": "Mystery Loader", "inputs": {}},
            "3": {"class_type": "CLIPTextEncode", "inputs": {"text": ["1", 0]}},
            "5": {"class_type": "KSampler", "inputs": {"positive": ["3", 0]}},
        }
        result = extract(prompt_record(json.dumps(graph)))
        self.assertEqual(result.status, "unextracted")


class MultipleAnchorTest(unittest.TestCase):
    def test_agreeing_anchors_are_adopted(self):
        body = api_graph(**graph(
            clip("7", "pos"), clip("8", "neg"),
            sampler("6", ["7", 0], ["8", 0]),
            sampler("9", ["7", 0], ["8", 0]),
        ))
        result = extract(prompt_record(body))
        self.assertEqual((result.pos, result.neg), ("pos", "neg"))
        self.assertEqual(len(result.provenance["anchors"]), 2)

    def test_mismatching_anchors_are_unextracted(self):
        body = api_graph(**graph(
            clip("7", "pos1"), clip("8", "neg1"),
            clip("10", "pos2"), clip("11", "neg2"),
            sampler("6", ["7", 0], ["8", 0]),
            sampler("9", ["10", 0], ["11", 0]),
        ))
        result = extract(prompt_record(body))
        self.assertEqual(result.status, "unextracted")
        self.assertEqual(result.provenance["reason"], "anchor_mismatch")
        self.assertEqual(len(result.provenance["anchors"]), 2)
        # 各アンカーの解決結果は provenance に残る（どれが本線かは決めない）。
        # 本文自体は役割が決まっているため unconnected には落とさない。
        self.assertEqual(result.unconnected_texts, [])

    def test_one_unresolved_anchor_makes_the_pair_mismatch(self):
        body = api_graph(**graph(
            clip("7", "pos"), clip("8", "neg"),
            ("9", {"class_type": "Mystery Loader", "inputs": {}}),
            sampler("6", ["7", 0], ["8", 0]),
            sampler("10", ["9", 0], ["9", 0]),
        ))
        result = extract(prompt_record(body))
        self.assertEqual(result.status, "unextracted")
        self.assertEqual(result.provenance["reason"], "anchor_mismatch")


class GuiderTest(unittest.TestCase):
    def test_cfgguider_through_sampler_custom_advanced(self):
        body = api_graph(**graph(
            clip("7", "pos"), clip("8", "neg"),
            ("9", {"class_type": "CFGGuider",
                   "inputs": {"cfg": 3.5, "model": ["4", 0],
                              "positive": ["7", 0], "negative": ["8", 0]}}),
            ("10", {"class_type": "SamplerCustomAdvanced",
                    "inputs": {"noise": ["11", 0], "guider": ["9", 0],
                               "sampler": ["12", 0], "sigmas": ["13", 0],
                               "latent_image": ["5", 0]}}),
        ))
        result = extract(prompt_record(body))
        self.assertEqual((result.pos, result.neg), ("pos", "neg"))

    def test_basicguider_conditioning_is_positive(self):
        body = api_graph(**graph(
            clip("7", "pos"),
            ("9", {"class_type": "BasicGuider", "inputs": {"model": ["4", 0], "conditioning": ["7", 0]}}),
            ("10", {"class_type": "SamplerCustomAdvanced",
                    "inputs": {"noise": ["11", 0], "guider": ["9", 0],
                               "sampler": ["12", 0], "sigmas": ["13", 0],
                               "latent_image": ["5", 0]}}),
        ))
        result = extract(prompt_record(body))
        self.assertEqual(result.pos, "pos")
        self.assertEqual(result.neg, "")

    def test_sampler_custom_with_direct_ports(self):
        body = api_graph(**graph(
            clip("7", "pos"), clip("8", "neg"),
            ("10", {"class_type": "SamplerCustom",
                    "inputs": {"add_noise": True, "noise_seed": 1, "cfg": 7.0,
                               "positive": ["7", 0], "negative": ["8", 0],
                               "sampler": ["12", 0], "sigmas": ["13", 0],
                               "latent_image": ["5", 0]}}),
        ))
        result = extract(prompt_record(body))
        self.assertEqual((result.pos, result.neg), ("pos", "neg"))

    def test_unknown_guider_is_not_traversed(self):
        body = api_graph(**graph(
            clip("7", "pos"), clip("8", "neg"),
            ("9", {"class_type": "Custom Guider",
                   "inputs": {"positive": ["7", 0], "negative": ["8", 0]}}),
            ("10", {"class_type": "SamplerCustomAdvanced",
                    "inputs": {"guider": ["9", 0], "noise": ["11", 0]}}),
        ))
        result = extract(prompt_record(body))
        self.assertEqual(result.status, "unextracted")


class ParametersFallbackTest(unittest.TestCase):
    PARAMETERS = "fallback pos\nNegative prompt: fallback neg\nSteps: 20"

    def test_fallback_fires_when_graph_resolves_nothing(self):
        body = api_graph(**graph(
            ("11", {"class_type": "SDPromptReader", "inputs": {}}),
            clip("7", ["11", 0]), clip("8", "neg"), sampler("6", ["7", 0], ["8", 0]),
        ))
        result = extract([
            Record(source="PngText", keyword="prompt", body=body),
            Record(source="PngText", keyword="parameters", body=self.PARAMETERS),
        ])
        self.assertEqual(result.source, "comfyui")
        self.assertEqual((result.pos, result.neg), ("fallback pos", "fallback neg"))
        self.assertEqual(result.provenance, {"kind": "comfyui.parameters_fallback"})

    def test_fallback_does_not_override_graph_result(self):
        body = api_graph(**graph(clip("7", "pos"), clip("8", "neg"), sampler("6", ["7", 0], ["8", 0])))
        result = extract([
            Record(source="PngText", keyword="prompt", body=body),
            Record(source="PngText", keyword="parameters", body=self.PARAMETERS),
        ])
        self.assertEqual(result.pos, "pos")
        self.assertEqual(result.provenance, {"kind": "comfyui.prompt"})

    def test_fallback_is_not_used_without_comfyui_candidate(self):
        result = extract([Record(source="PngText", keyword="parameters", body=self.PARAMETERS)])
        self.assertEqual(result.source, "a1111")

    def test_json_parameters_do_not_fall_back(self):
        body = api_graph(**graph(
            ("11", {"class_type": "SDPromptReader", "inputs": {}}),
            clip("7", ["11", 0]), sampler("6", ["7", 0], ["11", 0]),
        ))
        result = extract([
            Record(source="PngText", keyword="prompt", body=body),
            Record(source="PngText", keyword="parameters", body='{"sui_image_params": {"prompt": "sw"}}'),
        ])
        self.assertEqual(result.source, "swarmui")
        self.assertEqual(result.pos, "sw")


class WorkflowFormatTest(unittest.TestCase):
    def test_ui_workflow_with_widgets_and_links(self):
        workflow = {
            "nodes": [
                {"id": 11, "type": "PrimitiveStringMultiline", "widgets_values": ["linked pos"], "inputs": []},
                {"id": 7, "type": "CLIPTextEncode", "widgets_values": [""],
                 "inputs": [{"name": "text", "link": 1}]},
                {"id": 8, "type": "CLIPTextEncode", "widgets_values": ["neg"], "inputs": []},
                {"id": 6, "type": "KSampler", "widgets_values": [1, 20, 7.0, "euler", "normal", 1.0],
                 "inputs": [{"name": "positive", "link": 2}, {"name": "negative", "link": 3}]},
            ],
            "links": [
                [1, 11, 0, 7, 0, "STRING"],
                [2, 7, 0, 6, 1, "CONDITIONING"],
                [3, 8, 0, 6, 2, "CONDITIONING"],
            ],
        }
        result = extract(workflow_record(json.dumps(workflow)))
        self.assertEqual(result.provenance, {"kind": "comfyui.workflow"})
        self.assertEqual((result.pos, result.neg), ("linked pos", "neg"))

    def test_reroute_is_relayed(self):
        workflow = {
            "nodes": [
                {"id": 7, "type": "CLIPTextEncode", "widgets_values": ["pos"], "inputs": []},
                {"id": 10, "type": "Reroute", "inputs": [{"name": "", "link": 1}]},
                {"id": 6, "type": "KSampler", "widgets_values": [],
                 "inputs": [{"name": "positive", "link": 2}]},
            ],
            "links": [
                [1, 7, 0, 10, 0, "CONDITIONING"],
                [2, 10, 0, 6, 0, "CONDITIONING"],
            ],
        }
        result = extract(workflow_record(json.dumps(workflow)))
        self.assertEqual(result.pos, "pos")

    def test_normalize_reports_format(self):
        self.assertIsNone(normalize("workflow", json.dumps({"nodes": [], "links": []})))
        normalized = normalize("prompt", api_graph(**graph(clip("7", "x"))))
        self.assertEqual(normalized.fmt, "prompt")

    def test_xmp_prompt_record_is_not_a_candidate(self):
        body = api_graph(**graph(clip("7", "pos"), clip("8", "neg"), sampler("6", ["7", 0], ["8", 0])))
        result = extract([Record(source="PngXmp", keyword="prompt", body=body)])
        self.assertEqual(result.source, "unknown")


class WorkflowOnlyImageTest(unittest.TestCase):
    def test_workflow_only_records_are_extracted(self):
        workflow = {
            "nodes": [
                {"id": 8, "type": "CLIPTextEncode", "widgets_values": ["neg"], "inputs": []},
                {"id": 7, "type": "CLIPTextEncode", "widgets_values": ["pos"], "inputs": []},
                {"id": 6, "type": "KSampler", "widgets_values": [1, 20, 7.0, "euler", "normal", 1.0],
                 "inputs": [{"name": "positive", "link": 1}, {"name": "negative", "link": 2}]},
            ],
            "links": [
                [1, 7, 0, 6, 1, "CONDITIONING"],
                [2, 8, 0, 6, 2, "CONDITIONING"],
            ],
        }
        result = extract(workflow_record(json.dumps(workflow)))
        self.assertEqual((result.pos, result.neg), ("pos", "neg"))
        self.assertEqual(result.provenance["kind"], "comfyui.workflow")


if __name__ == "__main__":
    unittest.main()
