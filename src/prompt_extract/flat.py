"""フラット形式の抽出と候補の振り分け（REQ-L6）。

NovelAI / A1111 / SwarmUI / InvokeAI の抽出元・優先順位・部分抽出の扱いは
仕様 §3 の規則による。ここはその実装だけを置く。

正規化はしない（REQ-L3）。pos/neg は原文のまま返す。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from .graph import JSON_WHITESPACE, strict_json_loads
from .records import PNG_PARAMETERS_SOURCES, Record

#: 生成元の識別子（REQ-L2）。
NOVELAI = "novelai"
COMFYUI = "comfyui"
A1111 = "a1111"
SWARMUI = "swarmui"
INVOKEAI = "invokeai"
UNKNOWN = "unknown"
NONE = "none"
ERROR = "error"

#: 複数候補の優先順位（仕様 §3）。
PRIORITY = (NOVELAI, COMFYUI, A1111, SWARMUI, INVOKEAI)


# --------------------------------------------------------------------------
# JSON ヘルパ
# --------------------------------------------------------------------------

def parse_json_object(text: str) -> dict | None:
    """本文が JSON オブジェクトなら dict、そうでなければ None。

    例外は投げない（REQ-L4）。深くネストした JSON で ``json`` が RecursionError を
    出す場合も「解析できない」として None を返す。
    """
    if not isinstance(text, str):
        return None
    stripped = text.strip(JSON_WHITESPACE)
    if not stripped.startswith("{"):
        return None
    try:
        value = strict_json_loads(stripped)
    except (ValueError, TypeError, RecursionError):
        return None
    return value if isinstance(value, dict) else None


# --------------------------------------------------------------------------
# A1111 の分割規則（仕様 §3）
# --------------------------------------------------------------------------

def _split_lines(text: str) -> list[str]:
    lines = [line[:-1] if line.endswith("\r") else line for line in text.split("\n")]
    while lines and lines[-1] == "":
        lines.pop()
    return lines


def split_a1111(text: str) -> tuple[str, str]:
    """``parameters`` テキストを (pos, neg) に分ける（仕様 §3）。

    行分割の規則だけを適用し、プロンプト本文の正規化はしない。
    """
    lines = _split_lines(text)
    has_parameter_line = bool(lines) and lines[-1].startswith("Steps:")
    if has_parameter_line:
        lines.pop()
    index = None
    for position, line in enumerate(lines):
        if line.startswith("Negative prompt:"):
            index = position
            break
    if index is None:
        return "\n".join(lines), ""
    pos = "\n".join(lines[:index])
    first = lines[index][len("Negative prompt:"):]
    if first.startswith(" "):
        first = first[1:]
    neg = "\n".join([first] + lines[index + 1:])
    return pos, neg


def looks_like_parameters(text: str) -> bool:
    """``parameters`` 形式テキストか（候補の振り分け用）。

    ``Negative prompt:`` 行または末尾の ``Steps:`` 行のどちらかを満たせば
    A1111 形式とみなす（仕様 §3）。
    """
    if not isinstance(text, str):
        return False
    lines = _split_lines(text)
    if any(line.startswith("Negative prompt:") for line in lines):
        return True
    return bool(lines) and lines[-1].startswith("Steps:")


# --------------------------------------------------------------------------
# NovelAI（仕様 §3）
# --------------------------------------------------------------------------

#: NovelAI 設定 JSON の判定に使うキー集合（既存の判定と同じもの）。
NOVELAI_SETTING_KEYS = (
    "uc",
    "sampler",
    "scale",
    "seed",
    "steps",
    "strength",
    "noise",
    "noise_schedule",
    "sm",
    "sm_dyn",
    "n_samples",
    "cfg_rescale",
)


def is_novelai_settings_json(body: str) -> bool:
    """NovelAI 設定 JSON の構造確認（JPEG COM 用）。

    - 設定キー（``NOVELAI_SETTING_KEYS``）を 2 個以上持つ JSON オブジェクト、または
    - ``Comment``（文字列）と ``Description`` を持つパック形式。
    """
    obj = parse_json_object(body)
    if obj is None:
        return False
    if sum(1 for key in NOVELAI_SETTING_KEYS if key in obj) >= 2:
        return True
    return isinstance(obj.get("Comment"), str) and "Description" in obj


def is_comfy_api_prompt_json(obj) -> bool:
    """API 形式の ComfyUI グラフ（空でなく、全値が class_type を持つオブジェクト）か。"""
    if not isinstance(obj, dict) or not obj:
        return False
    return all(
        isinstance(value, dict) and isinstance(value.get("class_type"), str)
        for value in obj.values()
    )


def is_workflow_node(node) -> bool:
    """workflow のノードらしい要素（id と type 文字列を持つオブジェクト）か。"""
    return (
        isinstance(node, dict)
        and node.get("id") is not None
        and isinstance(node.get("type"), str)
    )


def is_comfy_workflow_json(obj) -> bool:
    """UI 形式の ComfyUI workflow（nodes 配列＋links 配列＋ノードらしい要素）か。

    空配列や非ノード要素だけの ``nodes`` は workflow とみなさない。
    """
    return (
        isinstance(obj, dict)
        and isinstance(obj.get("nodes"), list)
        and isinstance(obj.get("links"), list)
        and any(is_workflow_node(node) for node in obj["nodes"])
    )


def is_workflow_json(obj) -> bool:
    """workflow 本文の構造判定（bare 形式または ``{"workflow": {...}}`` のラッパ）。"""
    if is_comfy_workflow_json(obj):
        return True
    if not isinstance(obj, dict):
        return False
    inner = obj.get("workflow")
    return isinstance(inner, dict) and is_comfy_workflow_json(inner)


def comfy_carrier_kinds(body: str) -> list[str]:
    """JPEG COM 本文が ComfyUI のグラフ JSON なら、その候補種別（prompt/workflow）を返す。

    汎用 JSON は該当しない。workflow はノードらしい要素が最低 1 つあることを要求する。
    """
    obj = parse_json_object(body)
    if obj is None:
        return []
    kinds: list[str] = []
    inner = obj.get("prompt")
    if isinstance(inner, dict) and is_comfy_api_prompt_json(inner):
        kinds.append("prompt")
    elif is_comfy_api_prompt_json(obj):
        kinds.append("prompt")
    if is_workflow_json(obj):
        kinds.append("workflow")
    return kinds


def novelai_comment_pair(body: str) -> tuple[str, str] | None:
    """JPEG COM の NovelAI 設定 JSON から (pos, neg) を作る。

    既存の ``novelai_pair`` を再利用する。通常は本文自身が設定 JSON
    （``prompt``／``uc``）。パック形式（``Comment`` が JSON 文字列 ＋
    ``Description``）では、``Comment`` を設定 JSON、``Description`` を pos として扱う。
    """
    obj = parse_json_object(body)
    if obj is None:
        return None
    if "prompt" in obj or "uc" in obj:
        pair = novelai_pair(body, None)
        if pair is not None:
            return pair
        # トップレベルの prompt が空などで pair にならない場合は、パック形式
        # （Comment が JSON 文字列＋Description）へフォールスルーする。
    nested = obj.get("Comment")
    if isinstance(nested, str):
        description = obj.get("Description")
        description = description if isinstance(description, str) and description != "" else None
        return novelai_pair(nested, description)
    return None


def novelai_pair(comment_body: str, description: str | None) -> tuple[str, str] | None:
    """NovelAI の (pos, neg)。NovelAI と判定できなければ None。

    判定条件は固定：「``Comment`` が JSON として解析でき、``prompt`` キーまたは
    ``uc`` キーを含むこと」。``Description`` 単独では判定しない。
    pos は ``Description`` の本文、無ければ ``Comment`` の ``prompt``。
    """
    obj = parse_json_object(comment_body)
    if obj is None:
        return None
    if "prompt" not in obj and "uc" not in obj:
        return None
    pos = description if description else None
    if pos is None:
        prompt = obj.get("prompt")
        pos = prompt if isinstance(prompt, str) and prompt != "" else None
    if pos is None:
        return None
    uc = obj.get("uc")
    neg = uc if isinstance(uc, str) else ""
    return pos, neg


# --------------------------------------------------------------------------
# SwarmUI / InvokeAI（仕様 §3）
# --------------------------------------------------------------------------

def swarmui_params(body: str) -> dict | None:
    """SwarmUI のパラメータ本体。``sui_image_params`` を持つ JSON のみ。"""
    obj = parse_json_object(body)
    if obj is None:
        return None
    inner = obj.get("sui_image_params")
    if isinstance(inner, dict):
        return inner
    return None


def swarmui_pair(params: dict) -> tuple[str, str] | None:
    pos = params.get("prompt")
    pos = pos if isinstance(pos, str) and pos != "" else None
    if pos is None:
        return None
    neg = params.get("negativeprompt")
    return pos, neg if isinstance(neg, str) else ""


def invokeai_pair(body: str) -> tuple[str, str] | None:
    """InvokeAI の現行形式（``invokeai_metadata``）。"""
    obj = parse_json_object(body)
    if obj is None:
        return None
    pos = obj.get("positive_prompt")
    pos = pos if isinstance(pos, str) and pos != "" else None
    if pos is None:
        return None
    neg = obj.get("negative_prompt")
    return pos, neg if isinstance(neg, str) else ""


# --------------------------------------------------------------------------
# レコードの振り分け（仕様 §3）
# --------------------------------------------------------------------------

@dataclass
class Candidates:
    """レコード群から集めた候補（優先順位の適用は extract 側）。"""

    description: str | None = None
    novelai: list[tuple[str, str]] = field(default_factory=list)
    comfy_graphs: list[tuple[str, str]] = field(default_factory=list)  # (kind, body)
    a1111: list[str] = field(default_factory=list)
    swarmui: list[tuple[str, str]] = field(default_factory=list)
    invokeai: list[tuple[str, str]] = field(default_factory=list)
    detected: set[str] = field(default_factory=set)
    #: 候補になり得たが採用しなかった経路のメモ（provenance の説明用）。
    notes: list[str] = field(default_factory=list)

    def fallback_parameters(self) -> str | None:
        return self.a1111[0] if self.a1111 else None


def collect(records: tuple[Record, ...]) -> Candidates:
    """レコード群を候補へ振り分ける（仕様 §3 の規則）。"""
    cand = Candidates()

    # Description（PNG テキストチャンク由来）は NovelAI の pos 代替と、
    # 全候補不成立時の pos に使う（仕様 §3）。
    for record in records:
        if record.is_xmp:
            continue
        if record.keyword == "Description" and record.source == "PngText":
            if cand.description is None and record.body != "":
                cand.description = record.body

    for record in records:
        if record.is_xmp:
            # XMP 由来は振り分け対象外。判定にも使わない。
            continue
        keyword = record.keyword
        body = record.body

        # --- NovelAI ---------------------------------------------------
        if keyword == "Comment" and record.source == "PngText":
            obj = parse_json_object(body)
            if obj is not None and ("prompt" in obj or "uc" in obj):
                cand.detected.add(NOVELAI)
                pair = novelai_pair(body, cand.description)
                if pair is not None:
                    cand.novelai.append(pair)

        # --- InvokeAI（現行形式） ---------------------------------------
        elif keyword == "invokeai_metadata":
            cand.detected.add(INVOKEAI)
            pair = invokeai_pair(body)
            if pair is not None:
                cand.invokeai.append(pair)

        # --- parameters 系 ---------------------------------------------
        elif keyword == "parameters" and record.source in PNG_PARAMETERS_SOURCES:
            _route_parameters(record, cand)

        # --- Exif UserComment ------------------------------------------
        elif keyword == "UserComment" and record.source in ("PngExif", "JpegExif", "WebpExif"):
            if parse_json_object(body) is not None:
                cand.detected.add(COMFYUI)
                cand.comfy_graphs.append(("prompt", body))
                params = swarmui_params(body)
                if params is not None:
                    cand.detected.add(SWARMUI)
                    pair = swarmui_pair(params)
                    if pair is not None:
                        cand.swarmui.append(pair)
            elif looks_like_parameters(body):
                cand.a1111.append(body)

        # --- Exif ImageDescription -------------------------------------
        elif keyword == "ImageDescription" and record.source in ("PngExif", "JpegExif", "WebpExif"):
            if looks_like_parameters(body):
                cand.a1111.append(body)

        # --- Exif Model（SwarmUI 旧形式） -------------------------------
        elif keyword == "Model" and record.source in ("PngExif", "JpegExif", "WebpExif"):
            params = swarmui_params(body)
            if params is not None:
                cand.detected.add(SWARMUI)
                pair = swarmui_pair(params)
                if pair is not None:
                    cand.swarmui.append(pair)

        # --- JPEG COM --------------------------------------------------
        elif record.source == "JpegComment":
            # 同じ本文から該当する候補をすべて集める（上位候補の pair が
            # 不成立でも下位候補を落とさない。優先順位は extract 側で決まる）。
            if is_novelai_settings_json(body):
                cand.detected.add(NOVELAI)
                pair = novelai_comment_pair(body)
                if pair is not None:
                    cand.novelai.append(pair)
            comfy_kinds = comfy_carrier_kinds(body)
            if comfy_kinds:
                cand.detected.add(COMFYUI)
                for kind in comfy_kinds:
                    cand.comfy_graphs.append((kind, body))
            params = swarmui_params(body)
            if params is not None:
                cand.detected.add(SWARMUI)
                pair = swarmui_pair(params)
                if pair is not None:
                    cand.swarmui.append(pair)
            if looks_like_parameters(body):
                cand.a1111.append(body)

    # `prompt` キー（ComfyUI API 形式）は最後にまとめて拾う。順序は
    # 「レコード順（重複した由来も含む）」を保つ。
    for record in records:
        if record.is_xmp:
            continue
        if record.keyword == "prompt" and record.source in ("PngText", "Trailing", "PngUnproven"):
            # 生成元の判定は pos の取得成否とは独立（仕様 §3）。
            # `prompt` キーがあれば comfyui と判定する。
            cand.detected.add(COMFYUI)
            if parse_json_object(record.body) is not None:
                cand.comfy_graphs.append(("prompt", record.body))
            else:
                # JSON でない `prompt` は辿りの対象にしない（推測しない）。
                cand.notes.append("prompt-not-json")
        elif record.keyword == "workflow" and record.source in ("PngText", "Trailing", "PngUnproven"):
            obj = parse_json_object(record.body)
            if obj is None:
                cand.detected.add(COMFYUI)
                cand.notes.append("workflow-not-json")
            elif is_workflow_json(obj):
                cand.detected.add(COMFYUI)
                cand.comfy_graphs.append(("workflow", record.body))
            # それ以外（空配列・非ノード要素だけの JSON）は workflow とみなさない
            # （生成元の判定にも使わない）。

    # 重複候補の除去（同じ本文が複数経路で届くことがある）。
    cand.a1111 = _dedupe(cand.a1111)
    # API 形式（prompt）を UI 形式（workflow）より先に見る。同じ形式の中では
    # レコード順を保つ（「レコード順に最初に pos が取れた候補」と同じ）。
    cand.comfy_graphs = _dedupe(
        [item for item in cand.comfy_graphs if item[0] == "prompt"]
        + [item for item in cand.comfy_graphs if item[0] != "prompt"]
    )
    return cand


def _route_parameters(record: Record, cand: Candidates) -> None:
    """``parameters`` レコードの振り分け（A1111 か SwarmUI か）。"""
    params = swarmui_params(record.body)
    if params is not None:
        cand.detected.add(SWARMUI)
        pair = swarmui_pair(params)
        if pair is not None:
            cand.swarmui.append(pair)
        return
    if parse_json_object(record.body) is not None:
        # JSON だが SwarmUI でも A1111 でもない → どちらにも入れない。
        cand.notes.append("parameters-json-unknown")
        return
    if looks_like_parameters(record.body):
        cand.a1111.append(record.body)


def _dedupe(items):
    seen = set()
    out = []
    for item in items:
        if item in seen:
            continue
        seen.add(item)
        out.append(item)
    return out
