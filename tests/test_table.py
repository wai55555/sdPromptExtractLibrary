"""表（REQ-L8）の整合性テスト。

表に足す条件は「実コードの ``NODE_CLASS_MAPPINGS`` キー、または実プロンプトでの
裏取り」。ここでは各行に根拠（``verified``）があること、役割の定義が矛盾しない
ことを機械的に検査する。
"""

import unittest

from prompt_extract import table


class TableIntegrityTest(unittest.TestCase):
    def test_every_row_has_verification(self):
        for class_type, spec in table.TABLE.items():
            self.assertTrue(spec.verified, class_type)
            self.assertTrue(
                spec.verified.startswith(("core:", "real:", "aiMetaViewer", "frontend")),
                f"{class_type}: unclassified evidence {spec.verified!r}",
            )

    def test_class_type_is_stored_verbatim(self):
        for class_type, spec in table.TABLE.items():
            self.assertEqual(spec.class_type, class_type)
            self.assertEqual(spec.class_type, spec.class_type.strip())

    def test_kinds_are_known(self):
        known = {
            table.ANCHOR, table.GUIDER, table.ENCODER, table.ENCODER_PORTS,
            table.ROLE_TEXT, table.TEXT, table.CONCAT, table.RELAY,
            table.RELAY_PORTS, table.COMBINE, table.COMBINE_ROLES, table.ZERO,
            table.DYNAMIC, table.EXTERNAL,
        }
        for class_type, spec in table.TABLE.items():
            self.assertIn(spec.kind, known, class_type)

    def test_anchors_have_a_source_of_conditioning(self):
        for class_type, spec in table.TABLE.items():
            if spec.kind != table.ANCHOR:
                continue
            self.assertTrue(
                spec.positive or spec.negative or spec.guider,
                f"{class_type}: anchor without conditioning input",
            )

    def test_role_rows_define_roles(self):
        for class_type, spec in table.TABLE.items():
            if spec.kind in (table.ROLE_TEXT, table.ENCODER_PORTS, table.RELAY_PORTS):
                self.assertTrue(spec.roles or spec.role, class_type)

    def test_output_roles_use_known_names(self):
        for class_type, spec in table.TABLE.items():
            for role in spec.outputs:
                self.assertIn(role, ("", "positive", "negative"), class_type)

    def test_widget_names_do_not_include_sockets_of_core_nodes(self):
        # ウィジェット名は「ウィジェットの順序」。ソケット専用の入力は入れない。
        sockets = {
            "CLIPTextEncode": {"clip"},
            "KSampler": {"model", "positive", "negative", "latent_image"},
            "CLIPTextEncodeSDXL": {"clip"},
        }
        for class_type, names in sockets.items():
            spec = table.TABLE[class_type]
            self.assertTrue(spec.widgets)
            self.assertFalse(set(spec.widgets) & names, class_type)

    def test_core_rows_reference_real_node_names(self):
        # ComfyUI 本体の NODE_CLASS_MAPPINGS / comfy_extras に実在する名前だけを
        # core: 根拠として認める（手作業の転記ミスを防ぐための固定リスト）。
        core = {
            "KSampler", "KSamplerAdvanced", "CLIPTextEncode", "CLIPTextEncodeSDXL",
            "CLIPTextEncodeSDXLRefiner", "CLIPTextEncodeFlux", "CLIPTextEncodeSD3",
            "CLIPTextEncodePixArtAlpha", "CLIPTextEncodeHunyuanDiT",
            "ConditioningCombine", "ConditioningConcat", "ConditioningAverage",
            "ConditioningZeroOut", "ConditioningSetArea", "ConditioningSetAreaPercentage",
            "ConditioningSetAreaStrength", "ConditioningSetMask",
            "ConditioningSetTimestepRange", "ConditioningMultiply",
            "ControlNetApplyAdvanced", "PrimitiveString", "PrimitiveStringMultiline",
            "StringConcatenate", "SamplerCustom", "SamplerCustomAdvanced",
            "CFGGuider", "BasicGuider", "DualCFGGuider", "LTXVConditioning",
            "LTXVCropGuides", "LoadImage", "Reroute",
        }
        for class_type, spec in table.TABLE.items():
            if spec.verified.startswith("core:"):
                self.assertIn(class_type, core)

    def test_anchor_lookup(self):
        names = {spec.class_type for spec in table.anchors()}
        self.assertIn("KSampler", names)
        self.assertIn("KSamplerAdvanced", names)
        self.assertIn("SamplerCustom", names)
        self.assertIn("SamplerCustomAdvanced", names)
        self.assertNotIn("SamplerCustomAdvanced", {n for n in names if n == "CFGGuider"})

    def test_phase1_added_nodes_have_real_evidence(self):
        for class_type in ("KSampler //Inspire", "CR Combine Prompt",
                           "CR Text Concatenate", "WeiLinComfyUIPromptAllInOneNeg"):
            spec = table.TABLE[class_type]
            self.assertTrue(spec.verified.startswith("real:"), class_type)

    def test_phase1_added_node_kinds(self):
        self.assertEqual(table.TABLE["KSampler //Inspire"].kind, table.ANCHOR)
        self.assertEqual(table.TABLE["CR Combine Prompt"].kind, table.CONCAT)
        self.assertEqual(table.TABLE["CR Text Concatenate"].kind, table.CONCAT)
        self.assertEqual(table.TABLE["WeiLinComfyUIPromptAllInOneNeg"].kind, table.TEXT)

    def test_unknown_class_type_is_not_resolved(self):
        self.assertIsNone(table.spec_of("Mystery Loader"))
        self.assertIsNone(table.spec_of(None))


if __name__ == "__main__":
    unittest.main()
