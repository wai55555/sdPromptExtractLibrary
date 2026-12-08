"""ノード意味論の表（REQ-L8）。

ノード種別ごとの意味論（入力キー、出力スロットの役割、静的解決の可否）は
**この表だけ**が持ち、辿りのコードに散らさない。

表への追加・変更の条件（仕様 §4.2）: 対象ノードの ``class_type`` を実コードの
``NODE_CLASS_MAPPINGS`` キー、または実プロンプトで裏取りしてから行う。
表示名の転記は禁止。各行の ``verified`` に根拠を残す。

根拠の書き方:
- ``core:nodes.py:CLIPTextEncode`` … ComfyUI 本体のソースで ``class_type`` を確認
- ``real:<実サンプル数>`` … 実プロンプト（E: の実画像）で入力キーを確認
"""

from __future__ import annotations

from dataclasses import dataclass, field

# --- 役割カテゴリ（仕様 §4.2 の分類） -------------------------------------
ANCHOR = "anchor"                # CONDITIONING の pos/neg を持ち辿りの起点
GUIDER = "guider"                # SamplerCustom 系の guider 入力の先
ENCODER = "encoder"              # text → CONDITIONING（役割は下流で決まる）
ENCODER_PORTS = "encoder_ports"  # pos/neg を明示したテキスト入力を持ち、出力スロットも役割を持つ
ROLE_TEXT = "role_text"          # キー／スロット自体が pos/neg を表す
TEXT = "text"                    # STRING を出すだけ
CONCAT = "concat"                # 連結・変換（決定的に計算できるものだけ）
RELAY = "relay"                  # 通過（単一 conditioning、役割を引き継ぐ）
RELAY_PORTS = "relay_ports"      # 通過（pos/neg を明示、出力スロットに役割）
COMBINE = "combine"              # 条件付けの結合・加工（役割が決まらない）
COMBINE_ROLES = "combine_roles"  # 結合（両入力が同じ役割に解決できれば採用。U-L6）
ZERO = "zero"                    # 条件付けを捨てる
DYNAMIC = "dynamic"              # Wildcard／動的プロンプト（静的に決まる範囲のみ）
EXTERNAL = "external"            # 外部・実行時由来（静的解決しない）


@dataclass(frozen=True)
class NodeSpec:
    class_type: str
    kind: str
    category: str
    verified: str
    #: テキストフィールド（スキーマ宣言順）。複数ある場合は合成規則に従う。
    fields: tuple[str, ...] = ()
    #: ウィジェットの名前（UI 形式 ``widgets_values`` の位置対応）。スキーマ順。
    widgets: tuple[str, ...] = ()
    #: アンカーの入力キー。
    positive: str | None = None
    negative: str | None = None
    guider: str | None = None
    #: 単一 conditioning の入力キー（RELAY）。
    conditioning: str | None = None
    #: 役割固定（ROLE_TEXT）の役割。
    role: str | None = None
    #: RELAY_PORTS の「入力キー → 役割」。
    roles: dict[str, str] = field(default_factory=dict)
    #: RELAY_PORTS の出力スロットの役割（0 始まり）。
    outputs: tuple[str, ...] = ()
    #: CONCAT の固定パーツ名。
    parts: tuple[str, ...] = ()
    #: CONCAT の可変パーツ名の正規表現と並び順。
    parts_pattern: str | None = None
    parts_sort: str | None = None
    #: CONCAT の区切り指定フィールドと既定値。
    delimiter_field: str | None = None
    default_delimiter: str = ""
    #: COMBINE_ROLES で「宣言した入力が全部そろっていること」を要求するか。
    required_all: bool = False
    #: CONCAT で「宣言したパーツが全部つながっていること」を要求し、空パーツも
    #: 区切り込みで連結するか（U-L11: CR Combine Prompt / CR Text Concatenate）。
    strict_parts: bool = False
    #: DYNAMIC で優先するフィールド（先頭ほど優先）。
    prefer: tuple[str, ...] = ()


def _row(*args, **kwargs) -> NodeSpec:
    return NodeSpec(*args, **kwargs)


# 仕様 §4.2 の「シンク／スケジュール等の終端の扱い」は、表に行を置かないことで
# 表現する。``SaveImage`` / ``PreviewImage``（シンク）や ``BasicScheduler`` /
# ``KSamplerSelect`` / ``RandomNoise``（スケジュール・ノイズ）は CONDITIONING の
# 経路に現れず、テキストも出さない。表に無いノードは辿らず未解決にするので、
# これらが pos/neg として読まれることはない（推測しない）。行を足すのは
# 「終端なのに辿りを止めてはいけない」実例が出たときに行う。

#: 表本体。``class_type`` は実コード／実プロンプトで裏取りした文字列のみ。
TABLE: dict[str, NodeSpec] = {}


def _register(spec: NodeSpec) -> None:
    if spec.class_type in TABLE:
        raise ValueError(f"duplicate class_type in table: {spec.class_type}")
    TABLE[spec.class_type] = spec


# --------------------------------------------------------------------------
# アンカー
# --------------------------------------------------------------------------
for spec in (
    _row("KSampler", ANCHOR, "アンカー", "core:nodes.py:KSampler (real:687)",
         positive="positive", negative="negative",
         widgets=("seed", "steps", "cfg", "sampler_name", "scheduler", "denoise")),
    _row("KSamplerAdvanced", ANCHOR, "アンカー", "core:nodes.py:KSamplerAdvanced",
         positive="positive", negative="negative",
         widgets=("add_noise", "noise_seed", "steps", "cfg", "sampler_name",
                  "scheduler", "start_at_step", "end_at_step", "return_with_leftover_noise")),
    _row("KSampler_A1111", ANCHOR, "アンカー", "real:5 (Efficiency Nodes 系)",
         positive="positive", negative="negative",
         widgets=("seed", "seed_mode", "steps", "cfg", "sampler_name", "scheduler", "denoise", "ensd")),
    _row("KSampler //Inspire", ANCHOR, "アンカー",
         "real:1,109 ノード／1,022 ページ（positive/negative を持つ。Impack Inspire Pack。"
         "全ページで入力キーが同一）",
         positive="positive", negative="negative"),
    _row("KSampler (Efficient)", ANCHOR, "アンカー",
         "real:22（positive→[Efficient Loader,1]、negative→[Efficient Loader,2]。"
         "出力スロット1/2は下流アンカーへ pos/neg を中継）",
         positive="positive", negative="negative",
         roles={"positive": "positive", "negative": "negative"},
         outputs=("", "positive", "negative")),
    _row("SamplerCustom", ANCHOR, "アンカー", "core:comfy_extras/nodes_custom_sampler.py:SamplerCustom",
         positive="positive", negative="negative",
         widgets=("add_noise", "noise_seed", "cfg")),
    _row("SamplerCustomAdvanced", ANCHOR, "アンカー",
         "core:comfy_extras/nodes_custom_sampler.py:SamplerCustomAdvanced",
         guider="guider"),
):
    _register(spec)

# --------------------------------------------------------------------------
# guider（公式 guider のみ。U-L4 決定）
# --------------------------------------------------------------------------
for spec in (
    _row("CFGGuider", GUIDER, "アンカー", "core:nodes_custom_sampler.py:CFGGuider",
         positive="positive", negative="negative", widgets=("cfg",)),
    _row("BasicGuider", GUIDER, "アンカー", "core:nodes_custom_sampler.py:BasicGuider（conditioning 1本＝pos）",
         positive="conditioning"),
    _row("DualCFGGuider", GUIDER, "アンカー",
         "core:nodes_custom_sampler.py:DualCFGGuider（cond1/cond2 は2本の正条件で pos を決めない）",
         negative="negative",
         widgets=("cfg_conds", "cfg_cond2_negative", "style")),
):
    _register(spec)

# --------------------------------------------------------------------------
# 役割なしエンコーダ（text → CONDITIONING）
# --------------------------------------------------------------------------
for spec in (
    _row("CLIPTextEncode", ENCODER, "役割なしエンコーダ", "core:nodes.py:CLIPTextEncode (real:106)",
         fields=("text",), widgets=("text",)),
    _row("CLIPTextEncodeSDXL", ENCODER, "役割なしエンコーダ",
         "core:comfy_extras/nodes_clip_sdxl.py:CLIPTextEncodeSDXL",
         fields=("text_g", "text_l"),
         widgets=("width", "height", "crop_w", "crop_h", "target_width", "target_height",
                  "text_g", "text_l")),
    _row("CLIPTextEncodeSDXLRefiner", ENCODER, "役割なしエンコーダ",
         "core:comfy_extras/nodes_clip_sdxl.py:CLIPTextEncodeSDXLRefiner",
         fields=("text",), widgets=("ascore", "width", "height", "text")),
    _row("CLIPTextEncodeFlux", ENCODER, "役割なしエンコーダ",
         "core:comfy_extras/nodes_flux.py:CLIPTextEncodeFlux",
         fields=("clip_l", "t5xxl"), widgets=("clip_l", "t5xxl", "guidance")),
    _row("CLIPTextEncodeSD3", ENCODER, "役割なしエンコーダ",
         "core:comfy_extras/nodes_sd3.py:CLIPTextEncodeSD3",
         fields=("clip_l", "clip_g", "t5xxl"),
         widgets=("clip_l", "clip_g", "t5xxl", "empty_padding")),
    _row("CLIPTextEncodePixArtAlpha", ENCODER, "役割なしエンコーダ",
         "core:comfy_extras/nodes_pixart.py:CLIPTextEncodePixArtAlpha",
         fields=("text",), widgets=("width", "height", "text")),
    _row("CLIPTextEncodeHunyuanDiT", ENCODER, "役割なしエンコーダ",
         "core:comfy_extras/nodes_hunyuan.py:CLIPTextEncodeHunyuanDiT",
         fields=("bert", "mt5xl"), widgets=("bert", "mt5xl")),
    _row("BNK_CLIPTextEncodeAdvanced", ENCODER, "役割なしエンコーダ", "real:10（入力 clip/text）",
         fields=("text",)),
    _row("Efficient Loader", ENCODER_PORTS, "役割固定",
         "real:16（positive/negative がテキスト入力。出力スロット1/2が pos/neg）",
         roles={"positive": "positive", "negative": "negative"},
         outputs=("", "positive", "negative")),
    _row("easy fullLoader", ENCODER_PORTS, "役割固定",
         "aiMetaViewer 表（positive/negative 入力、出力スロット4/5）",
         roles={"positive": "positive", "negative": "negative"},
         outputs=("", "", "", "", "positive", "negative")),
    _row("CLIPTextEncodeWithWeight //Inspire", ENCODER, "役割なしエンコーダ",
         "real:4（入力 text/strength/add_weight/clip）", fields=("text",)),
    _row("smZ CLIPTextEncode", ENCODER, "役割なしエンコーダ",
         "real:1（入力 text）+ aiMetaViewer 表の text_g/text_l", fields=("text", "text_g", "text_l")),
    _row("Text to Conditioning", ENCODER, "役割なしエンコーダ", "aiMetaViewer 表（text）",
         fields=("text",)),
    _row("CLIPTextEncode (NSP)", ENCODER, "役割なしエンコーダ", "aiMetaViewer 表（text）",
         fields=("text",)),
):
    _register(spec)

# --------------------------------------------------------------------------
# 役割固定のテキスト保持者
# --------------------------------------------------------------------------
for spec in (
    _row("SDXL Power Prompt - Positive (rgthree)", ROLE_TEXT, "役割固定", "aiMetaViewer 表（prompt_g/prompt_l）",
         fields=("prompt_g", "prompt_l"), role="positive"),
    _row("SDXL Power Prompt - Simple / Negative (rgthree)", ROLE_TEXT, "役割固定",
         "aiMetaViewer 表（prompt_g/prompt_l）", fields=("prompt_g", "prompt_l"), role="negative"),
):
    _register(spec)

# --------------------------------------------------------------------------
# 純テキスト保持者（STRING）
# --------------------------------------------------------------------------
for spec in (
    _row("PrimitiveString", TEXT, "純テキスト保持者", "core:comfy_extras/nodes_primitive.py:PrimitiveString",
         fields=("value",), widgets=("value",)),
    _row("PrimitiveStringMultiline", TEXT, "純テキスト保持者",
         "core:comfy_extras/nodes_primitive.py:PrimitiveStringMultiline",
         fields=("value",), widgets=("value",)),
    _row("Text Multiline", TEXT, "純テキスト保持者", "real:81（入力 text）", fields=("text",)),
    _row("CR Text", TEXT, "純テキスト保持者", "real:110（入力 text）", fields=("text",)),
    _row("StringConstant", TEXT, "純テキスト保持者", "aiMetaViewer 表（string）", fields=("string",)),
    _row("StringConstantMultiline", TEXT, "純テキスト保持者", "aiMetaViewer 表（string）", fields=("string",)),
    _row("Text Prompt (JPS)", TEXT, "純テキスト保持者", "aiMetaViewer 表（text）", fields=("text",)),
    _row("WeiLinComfyUIPromptAllInOneNeg", TEXT, "純テキスト保持者",
         "real:552 ページ（negative フィールドに本文。役割は消費側が決める）",
         fields=("negative",)),
    _row("DF_Text", TEXT, "純テキスト保持者", "aiMetaViewer 表（Text）", fields=("Text",)),
    _row("DF_Text_Box", TEXT, "純テキスト保持者", "aiMetaViewer 表（Text）", fields=("Text",)),
):
    _register(spec)

# --------------------------------------------------------------------------
# 連結・変換（決定的に計算できるものだけ静的適用）
# --------------------------------------------------------------------------
for spec in (
    _row("StringConcatenate", CONCAT, "連結・変換", "core:comfy_extras/nodes_string.py:StringConcatenate",
         parts=("string_a", "string_b"), delimiter_field="delimiter", default_delimiter="",
         widgets=("string_a", "string_b", "delimiter")),
    _row("JoinStrings", CONCAT, "連結・変換", "real:1（string1/string2/delimiter）",
         parts=("string1", "string2"), delimiter_field="delimiter", default_delimiter=" "),
    _row("Text Concatenate", CONCAT, "連結・変換", "real:10（text_a/text_b/delimiter/clean_whitespace）",
         parts_pattern=r"^text_[a-z]$", parts_sort="alpha",
         delimiter_field="delimiter", default_delimiter=", "),
    _row("Text Concatenate (JPS)", CONCAT, "連結・変換",
         "aiMetaViewer 表（text1..text5, delimiter=comma/space 等の名前指定）",
         parts=("text1", "text2", "text3", "text4", "text5"),
         delimiter_field="delimiter", default_delimiter=" "),
    _row("CR Combine Prompt", CONCAT, "連結・変換",
         "real:552 ページ（Comfyroll。part1〜part4＋separator、全ページ同形）",
         parts=("part1", "part2", "part3", "part4"),
         delimiter_field="separator", default_delimiter="", strict_parts=True),
    _row("CR Text Concatenate", CONCAT, "連結・変換",
         "real:36 ページ（text1/text2＋separator、全ページ同形）。"
         "ウィジェット順はソースの INPUT_TYPES 宣言順（U-L12）",
         parts=("text1", "text2"), delimiter_field="separator", default_delimiter="",
         strict_parts=True, widgets=("text1", "text2", "separator")),
    _row("JoinStringMulti", CONCAT, "連結・変換", "aiMetaViewer 表（string_<n>）",
         parts_pattern=r"^string_\d+$", parts_sort="numeric",
         delimiter_field="delimiter", default_delimiter=" "),
    _row("SDPromptMerger", CONCAT, "連結・変換", "aiMetaViewer 表（text_g/text_l, 改行結合）",
         parts=("text_g", "text_l"), default_delimiter="\n"),
):
    _register(spec)

# --------------------------------------------------------------------------
# 通過ノード（テキストを持たず、辿りを止めてはいけないもの）
# --------------------------------------------------------------------------
for spec in (
    _row("Reroute", RELAY, "通過", "frontend ノード（実 workflow に出現）", conditioning=""),
    _row("ConditioningSetArea", RELAY, "通過", "core:nodes.py:ConditioningSetArea",
         conditioning="conditioning", widgets=("width", "height", "x", "y", "strength")),
    _row("ConditioningSetAreaPercentage", RELAY, "通過", "core:nodes.py:ConditioningSetAreaPercentage",
         conditioning="conditioning", widgets=("width", "height", "x", "y", "strength")),
    _row("ConditioningSetAreaStrength", RELAY, "通過", "core:nodes.py:ConditioningSetAreaStrength",
         conditioning="conditioning", widgets=("strength",)),
    _row("ConditioningSetMask", RELAY, "通過", "core:nodes.py:ConditioningSetMask",
         conditioning="conditioning", widgets=("strength", "set_cond_area")),
    _row("ConditioningSetTimestepRange", RELAY, "通過", "core:nodes.py:ConditioningSetTimestepRange",
         conditioning="conditioning", widgets=("start", "end")),
    _row("ConditioningMultiply", RELAY, "通過", "core:nodes.py:ConditioningMultiply",
         conditioning="conditioning", widgets=("multiplier",)),
    _row("LTXVConditioning", RELAY_PORTS, "通過", "core:comfy_extras/nodes_lt.py:LTXVConditioning",
         roles={"positive": "positive", "negative": "negative"},
         outputs=("positive", "negative"), widgets=("frame_rate",)),
    _row("LTXVCropGuides", RELAY_PORTS, "通過", "core:comfy_extras/nodes_lt.py:LTXVCropGuides",
         roles={"positive": "positive", "negative": "negative"},
         outputs=("positive", "negative")),
    _row("ControlNetApplyAdvanced", RELAY_PORTS, "通過", "core:nodes.py:ControlNetApplyAdvanced",
         roles={"positive": "positive", "negative": "negative"},
         outputs=("positive", "negative"),
         widgets=("strength", "start_percent", "end_percent")),
):
    _register(spec)

# --------------------------------------------------------------------------
# 条件付けの結合・加工（役割が決まらない）
# --------------------------------------------------------------------------
for spec in (
    _row("ConditioningCombine", COMBINE_ROLES, "結合・加工",
         "core:nodes.py:ConditioningCombine（conditioning_1/2。real:数件）",
         parts=("conditioning_1", "conditioning_2"), required_all=True),
    _row("ConditioningConcat", COMBINE_ROLES, "結合・加工",
         "core:nodes.py:ConditioningConcat（conditioning_to/from。real:数件）",
         parts=("conditioning_to", "conditioning_from"), required_all=True),
    _row("ImpactConcatConditionings", COMBINE_ROLES, "結合・加工",
         "real:17（conditioning1..N。番号順）",
         parts_pattern=r"^conditioning\d+$", parts_sort="numeric"),
    _row("ConditioningAverage", COMBINE, "結合・加工", "core:nodes.py:ConditioningAverage（conditioning_to/from）"),
    _row("ConditioningZeroOut", ZERO, "結合・加工", "core:nodes.py:ConditioningZeroOut"),
):
    _register(spec)

# --------------------------------------------------------------------------
# Wildcard／動的プロンプト（静的に決まる範囲のみ）
# --------------------------------------------------------------------------
for spec in (
    _row("ImpactWildcardProcessor", DYNAMIC, "Wildcard", "real:1（wildcard_text/populated_text）",
         fields=("populated_text", "wildcard_text"), prefer=("populated_text", "wildcard_text")),
    _row("ImpactWildcardEncode", DYNAMIC, "Wildcard", "aiMetaViewer 表（populated_text/wildcard_text）",
         fields=("populated_text", "wildcard_text"), prefer=("populated_text", "wildcard_text")),
    _row("WildcardEncode //Inspire", DYNAMIC, "Wildcard", "aiMetaViewer 表（populated_text/wildcard_text）",
         fields=("populated_text", "wildcard_text"), prefer=("populated_text", "wildcard_text")),
):
    _register(spec)

# --------------------------------------------------------------------------
# 外部・実行時由来（静的に解決しない）
# --------------------------------------------------------------------------
for spec in (
    _row("SDPromptReader", EXTERNAL, "外部・実行時", "real:2（別画像のプロンプトを実行時に読む）"),
    _row("SDBatchLoader", EXTERNAL, "外部・実行時", "real:2（フォルダ走査）"),
    _row("GoogleTranslateTextNode", EXTERNAL, "外部・実行時", "real:1（workflow。翻訳 API を実行時に呼ぶ）"),
    _row("LoadImage", EXTERNAL, "外部・実行時", "core:nodes.py:LoadImage"),
    _row("easy showAnything", EXTERNAL, "外部・実行時", "real:6（表示専用ノード）"),
):
    _register(spec)


def spec_of(class_type: str | None) -> NodeSpec | None:
    """``class_type`` の表引き。表に無ければ None（推測しない）。"""
    if not isinstance(class_type, str):
        return None
    return TABLE.get(class_type)


def anchors() -> tuple[NodeSpec, ...]:
    return tuple(s for s in TABLE.values() if s.kind == ANCHOR)
