"""グラフの正規化（REQ-L7）。

対象は2形式:

1. ``prompt``（API 形式）: ノード辞書＋ ``[node_id, slot]`` リンク
2. ``workflow``（UI 形式）: ノード配列＋ ``links`` 配列

どちらも内部では同じ表現（ノード id → ``class_type`` と入力）へ正規化してから辿る。
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass

from . import table

#: JSON の空白（RFC 8259 の ws）。Unicode の空白全般は strip しない
#: （serde_json は JSON の空白しか受け付けないため、境界をそろえる）。
JSON_WHITESPACE = " \t\r\n"


def _reject_constant(value):
    """serde_json と同じ厳密さで JSON を読む（NaN / Infinity を拒否）。

    ComfyUI の API 形式 `prompt` には、ウィジェットの評価結果が NaN になった
    ときに Python の ``json.dumps`` が書き出す bare ``NaN`` が現れる。importer は
    ``serde_json`` で解析するため、これを含む本文は「JSON として解析できない」
    扱いになる（importer 仕様 §6.4）。本ライブラリも同じ境界に合わせる。
    """
    raise ValueError(f"non-standard JSON constant: {value}")


def _strict_float(text: str) -> float:
    """有限でない数値（``1e999`` など）を拒否する（serde_json と同じ境界）。"""
    value = float(text)
    if not math.isfinite(value):
        raise ValueError(f"non-finite JSON number: {text}")
    return value


def _validate_strings(value) -> None:
    """文字列に単独サロゲートが含まれていないか確認する（serde_json と同じ境界）。"""
    stack = [value]
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            try:
                item.encode("utf-8")
            except UnicodeEncodeError as error:
                raise ValueError("invalid surrogate in JSON string") from error
        elif isinstance(item, dict):
            for key, nested in item.items():
                stack.append(key)
                stack.append(nested)
        elif isinstance(item, list):
            stack.extend(item)


def _max_nesting_depth(text: str) -> int:
    """文字列リテラルの外側での ``{`` / ``[`` の最大の入れ子の深さ。"""
    depth = 0
    max_depth = 0
    in_string = False
    escaped = False
    for char in text:
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char in "[{":
            depth += 1
            if depth > max_depth:
                max_depth = depth
        elif char in "]}":
            depth -= 1
    return max_depth


def _strict_int(text: str) -> int:
    """f64 の範囲を超える整数を拒否する（serde_json と同じ境界）。"""
    try:
        as_float = float(text)
    except (OverflowError, ValueError) as error:
        raise ValueError("JSON integer out of range") from error
    if not math.isfinite(as_float):
        raise ValueError("JSON integer out of range")
    return int(text)


#: serde_json の再帰上限（128）に合わせた、入れ子のコンテナの最大深さ。
MAX_JSON_DEPTH = 127


def strict_json_loads(text: str):
    """非標準定数・非有限数・単独サロゲート・深すぎる入れ子・範囲外整数を拒否する
    ``json.loads``（serde_json と同じ境界）。"""
    if _max_nesting_depth(text) > MAX_JSON_DEPTH:
        raise ValueError("JSON nesting too deep")
    value = json.loads(
        text,
        parse_constant=_reject_constant,
        parse_float=_strict_float,
        parse_int=_strict_int,
    )
    _validate_strings(value)
    return value


@dataclass(frozen=True)
class Graph:
    """正規化したグラフ。

    ``nodes`` の値は ``{"class_type": str, "inputs": dict[str, object]}``。
    入力の値は「文字列リテラル」または「リンク（タプル ``(node_id, slot)``）」。
    """

    fmt: str  # 'prompt' | 'workflow'
    nodes: dict[str, dict]
    order: tuple[str, ...]


def _link(value) -> tuple[str, int] | None:
    """API 形式のリンク ``[node_id, slot]`` をタプルにする。"""
    if isinstance(value, (list, tuple)) and len(value) == 2:
        target, slot = value
        if isinstance(target, str) and isinstance(slot, int) and not isinstance(slot, bool):
            return (target, slot)
    return None


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


# --------------------------------------------------------------------------
# API 形式
# --------------------------------------------------------------------------

def _from_api(obj: dict) -> Graph | None:
    inner = obj.get("prompt")
    source = inner if isinstance(inner, dict) else obj
    nodes: dict[str, dict] = {}
    order: list[str] = []
    for node_id, node in source.items():
        if not isinstance(node, dict):
            continue
        class_type = node.get("class_type")
        if not isinstance(class_type, str):
            continue
        inputs = node.get("inputs")
        if not isinstance(inputs, dict):
            inputs = {}
        normalized: dict[str, object] = {}
        for name, value in inputs.items():
            link = _link(value)
            normalized[name] = link if link is not None else value
        nodes[str(node_id)] = {"class_type": class_type, "inputs": normalized}
        order.append(str(node_id))
    if not nodes:
        return None
    return Graph(fmt="prompt", nodes=nodes, order=tuple(order))


# --------------------------------------------------------------------------
# UI（workflow）形式
# --------------------------------------------------------------------------

def _ui_links(raw) -> dict[object, tuple[str, int]]:
    """``links`` 配列からリンク id → (origin_id, origin_slot) を作る。"""
    links: dict[object, tuple[str, int]] = {}
    if not isinstance(raw, list):
        return links
    for entry in raw:
        if isinstance(entry, list) and len(entry) >= 5:
            link_id, origin_id, origin_slot = entry[0], entry[1], entry[2]
            if isinstance(origin_slot, bool) or not isinstance(origin_slot, int):
                continue
            links[link_id] = (str(origin_id), origin_slot)
        elif isinstance(entry, dict):
            link_id = entry.get("id")
            origin_id = entry.get("origin_id")
            origin_slot = entry.get("origin_slot")
            if link_id is None or origin_id is None:
                continue
            if isinstance(origin_slot, bool) or not isinstance(origin_slot, int):
                continue
            links[link_id] = (str(origin_id), origin_slot)
    return links


def _widget_values(node: dict, spec: table.NodeSpec | None) -> dict[str, object]:
    """``widgets_values`` をウィジェット名へ対応づける（表の宣言順）。"""
    values = node.get("widgets_values")
    if values is None or spec is None or not spec.widgets:
        return {}
    out: dict[str, object] = {}
    if isinstance(values, dict):
        for name in spec.widgets:
            if name in values:
                out[name] = values[name]
        return out
    if isinstance(values, list):
        # 位置対応は「宣言したウィジェット数と保存された値の数が一致する」ときだけ
        # 行う。数が違うと別のウィジェットの値を本文として読む恐れがあるため、
        # その場合は何も対応づけない（推測しない）。
        if len(values) != len(spec.widgets):
            return {}
        for name, value in zip(spec.widgets, values):
            out[name] = value
    return out


def _from_ui(obj: dict) -> Graph | None:
    raw_nodes = obj.get("nodes")
    if not isinstance(raw_nodes, list):
        inner = obj.get("workflow")
        if isinstance(inner, dict):
            return _from_ui(inner)
        return None
    links = _ui_links(obj.get("links"))
    nodes: dict[str, dict] = {}
    order: list[str] = []
    for node in raw_nodes:
        if not isinstance(node, dict):
            continue
        node_id = node.get("id")
        class_type = node.get("type")
        if node_id is None or not isinstance(class_type, str):
            continue
        spec = table.spec_of(class_type)
        normalized: dict[str, object] = dict(_widget_values(node, spec))
        for entry in node.get("inputs") or []:
            if not isinstance(entry, dict):
                continue
            name = entry.get("name")
            if not isinstance(name, str):
                continue
            link_id = entry.get("link")
            if link_id is None:
                continue
            target = links.get(link_id)
            if target is not None:
                normalized[name] = target
        nodes[str(node_id)] = {"class_type": class_type, "inputs": normalized}
        order.append(str(node_id))
    if not nodes:
        return None
    return Graph(fmt="workflow", nodes=nodes, order=tuple(order))


# --------------------------------------------------------------------------
# 入口
# --------------------------------------------------------------------------

def normalize(kind: str, body: str) -> Graph | None:
    """``prompt`` / ``workflow`` の生テキストを正規化する。

    解析できない（壊れた JSON、グラフでない）場合は None を返す。例外は投げない
    （REQ-L4：1件の失敗で全体を止めない）。
    """
    if not isinstance(body, str):
        return None
    text = body.strip(JSON_WHITESPACE)
    if not text.startswith("{"):
        return None
    try:
        obj = strict_json_loads(text)
    except (ValueError, TypeError, RecursionError):
        return None
    if not isinstance(obj, dict):
        return None
    if kind == "workflow":
        graph = _from_ui(obj)
        if graph is not None:
            return graph
        # workflow キーに UI 形式が入っている場合と、API 形式が紛れている場合の両方を見る。
        graph = _from_api(obj)
        if graph is not None and graph.fmt == "prompt":
            return graph
        return _from_ui(obj)
    graph = _from_api(obj)
    if graph is not None:
        return graph
    return _from_ui(obj)


def node_id_key(node_id: str):
    """ノード id の決定的な並び順（数値は数値として、他は文字列として）。"""
    try:
        return (0, int(node_id), "")
    except (TypeError, ValueError):
        return (1, 0, str(node_id))
