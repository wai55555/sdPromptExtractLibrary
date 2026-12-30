"""テーブル駆動のテキスト解決器（REQ-L8〜REQ-L11）。

役割はアンカーの入力キーだけから決める。スロットの並び順などからの推測はしない
（REQ-L10）。表に無い ``class_type`` は「辿らない」で止める。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import table
from .graph import Graph, node_id_key

#: JPS の名前付き区切り（aiMetaViewer の NAMED_DELIMITERS と同じ対応）。
NAMED_DELIMITERS = {
    "none": "",
    "space": " ",
    "comma": ", ",
    "newline": "\n",
    "new line": "\n",
}

_MAX_DEPTH = 64


@dataclass
class AnchorResolution:
    """アンカー1個の解決結果。"""

    node: str
    class_type: str
    pos: str | None
    neg: str | None

    def as_dict(self) -> dict:
        return {"node": self.node, "class_type": self.class_type,
                "pos": self.pos, "neg": self.neg}


@dataclass
class GraphResolution:
    """グラフ1件の解決結果。"""

    pos: str | None = None
    neg: str | None = None
    anchors: list[AnchorResolution] = field(default_factory=list)
    unconnected: list[str] = field(default_factory=list)
    reason: str | None = None

    @property
    def extracted(self) -> bool:
        return self.pos is not None


class Resolver:
    def __init__(self, graph: Graph) -> None:
        self.graph = graph
        self.used: set[str] = set()
        # 共有 DAG の再評価を避けるメモ（キー → (結果, 消費したノード, サブツリーの高さ)）。
        self._text_memo: dict[tuple[str, int], tuple[str | None, frozenset[str], int]] = {}
        self._cond_memo: dict[tuple[str, int, str], tuple[str | None, frozenset[str], int]] = {}
        self._max_depth_seen = 0

    # -- 入口 ---------------------------------------------------------
    def resolve(self) -> GraphResolution:
        anchors = [nid for nid in self.graph.order
                   if (spec := table.spec_of(self.graph.nodes[nid]["class_type"])) is not None
                   and spec.kind == table.ANCHOR]
        result = GraphResolution()
        if not anchors:
            result.reason = "no_anchor"
            result.unconnected = self._unconnected()
            return result

        for node_id in anchors:
            node = self.graph.nodes[node_id]
            spec = table.spec_of(node["class_type"])
            result.anchors.append(AnchorResolution(
                node=node_id,
                class_type=node["class_type"],
                pos=self._direction(node, spec, "positive"),
                neg=self._direction(node, spec, "negative"),
            ))

        pairs = {self._pair_key(a) for a in result.anchors}
        if len(pairs) == 1 and result.anchors[0].pos is not None:
            result.pos = result.anchors[0].pos
            result.neg = result.anchors[0].neg
        elif len(pairs) > 1:
            result.reason = "anchor_mismatch"
        else:
            result.reason = "no_text"

        result.unconnected = self._unconnected()
        return result

    @staticmethod
    def _pair_key(anchor: AnchorResolution) -> tuple[str | None, str]:
        """アンカー間の比較用。neg の未取得は空文字列として扱う（§6.3）。"""
        return (anchor.pos, anchor.neg if anchor.neg is not None else "")

    # -- アンカーから1方向 ---------------------------------------------
    def _direction(self, node: dict, spec: table.NodeSpec, role: str) -> str | None:
        # 役割が決まらなかった方向は、その試行で「消費」した印を巻き戻す。
        # 未接続テキストは「役割を決められなかった本文」なので、失敗した試行の
        # 途中で辿っただけのノードを消費済みにしてはいけない。
        before = set(self.used)
        text = self._direction_impl(node, spec, role)
        if text is None:
            self.used = before
        return text

    def _direction_impl(self, node: dict, spec: table.NodeSpec, role: str) -> str | None:
        inputs = node["inputs"]
        if spec.kind == table.ANCHOR and spec.guider:
            link = inputs.get(spec.guider)
            if link is None:
                return None
            return self._via_guider(link, role)
        key = spec.positive if role == "positive" else spec.negative
        if key is None:
            return None
        link = inputs.get(key)
        if link is None:
            return None
        return self._conditioning(link, role)

    def _via_guider(self, link, role: str) -> str | None:
        if not isinstance(link, tuple):
            return None
        node = self.graph.nodes.get(link[0])
        if node is None:
            return None
        spec = table.spec_of(node["class_type"])
        if spec is None or spec.kind != table.GUIDER:
            return None
        key = spec.positive if role == "positive" else spec.negative
        if key is None:
            return None
        next_link = node["inputs"].get(key)
        if next_link is None:
            return None
        return self._conditioning(next_link, role)

    # -- CONDITIONING を1段辿る ---------------------------------------
    def _conditioning(self, link, role: str, depth: int = 0) -> str | None:
        if depth > _MAX_DEPTH:
            if depth > self._max_depth_seen:
                self._max_depth_seen = depth
            return None
        if not isinstance(link, tuple):
            return None
        node_id, slot = link
        key = (node_id, slot, role)
        entry = self._cond_memo.get(key)
        if entry is not None:
            text, consumed, height = entry
            if depth + height <= _MAX_DEPTH:
                self.used.update(consumed)
                if depth + height > self._max_depth_seen:
                    self._max_depth_seen = depth + height
                return text
        previous_max = self._max_depth_seen
        self._max_depth_seen = max(previous_max, depth)
        used_before = set(self.used)
        text = self._conditioning_node(node_id, slot, role, depth)
        reached = self._max_depth_seen
        height = reached - depth
        if depth + height <= _MAX_DEPTH:
            self._cond_memo[key] = (text, frozenset(self.used - used_before), height)
        self._max_depth_seen = max(previous_max, reached)
        return text

    def _conditioning_node(self, node_id: str, slot: int, role: str, depth: int) -> str | None:
        node = self.graph.nodes.get(node_id)
        if node is None:
            return None
        spec = table.spec_of(node["class_type"])
        if spec is None:
            return None
        kind = spec.kind

        # 出力スロットに役割があるノード（中継兼アンカー等）は、要求された役割と
        # 一致するスロットのときだけ辿る。
        if spec.outputs and 0 <= slot < len(spec.outputs):
            out_role = spec.outputs[slot]
            if out_role in ("positive", "negative"):
                if out_role != role:
                    return None
                key = spec.roles.get(role)
                if key is None:
                    return None
                value = node["inputs"].get(key)
                if value is None:
                    return None
                if isinstance(value, str):
                    return value or None
                if spec.kind == table.ENCODER_PORTS:
                    # 深さは引き継ぐ（0 に戻すと Python/Rust で境界がずれる）。
                    text = self._text(value, depth + 1)
                    if text:
                        return text
                return self._conditioning(value, role, depth + 1)

        if kind in (table.ENCODER, table.ROLE_TEXT):
            if kind == table.ROLE_TEXT and spec.role != role:
                return None
            return self._fields_text(node_id, node, spec)

        if kind == table.RELAY:
            next_link = self._relay_link(node, spec, slot)
            if next_link is None:
                return None
            return self._conditioning(next_link, role, depth + 1)

        if kind == table.COMBINE_ROLES:
            # U-L6: 両入力が同じ役割に解決できる場合のみ、入力順に連結して採用する。
            # 役割の混在・未解決の入力があれば決めない（推測しない）。
            names = self._parts(node, spec)
            present = [name for name in names if node["inputs"].get(name) is not None]
            if not present:
                return None
            if spec.required_all and len(present) != len(names):
                return None
            texts: list[str] = []
            for name in names:
                link = node["inputs"].get(name)
                if link is None:
                    continue
                text = self._conditioning(link, role, depth + 1)
                if text is None:
                    # U-L10: 片方が text="" のエンコーダなら空テキストとして連結する
                    # （空エンコーダは "" に解決できる。未解決入力とは扱わない）。
                    if self._is_empty_encoder(link):
                        text = ""
                    else:
                        return None
                texts.append(text)
            joined = "".join(texts)
            # 両方（全部）が空のときだけ未抽出（U-L10）。
            return joined or None

        if kind == table.RELAY_PORTS:
            if slot < 0 or slot >= len(spec.outputs):
                return None
            if spec.outputs[slot] != role:
                return None
            key = spec.roles.get(role)
            if key is None:
                return None
            next_link = node["inputs"].get(key)
            if next_link is None:
                return None
            return self._conditioning(next_link, role, depth + 1)

        # テキストを出すノードが CONDITIONING の位置に繋がっている場合は、
        # アンカーの入力キーが役割を明示しているので（pos/neg）、その本文を
        # その役割のテキストとして解決する（``docs/decisions.md`` の D-4）。
        if kind in (table.TEXT, table.CONCAT, table.DYNAMIC):
            text = self._text((node_id, slot), depth + 1)
            return text or None

        # COMBINE / ZERO / EXTERNAL / ANCHOR / GUIDER は CONDITIONING の役割を
        # 決められない。推測しない（REQ-L10）。
        return None

    def _is_empty_encoder(self, link) -> bool:
        """``text=""`` のエンコーダ（直リンク）か。U-L10 の判定に使う。"""
        if not isinstance(link, tuple):
            return False
        node = self.graph.nodes.get(link[0])
        if node is None:
            return False
        spec = table.spec_of(node["class_type"])
        if spec is None or spec.kind not in (table.ENCODER, table.ENCODER_PORTS):
            return False
        saw_field = False
        for name in spec.fields:
            value = node["inputs"].get(name)
            if value is None:
                continue
            saw_field = True
            if not (isinstance(value, str) and value == ""):
                return False
        return saw_field

    def _relay_link(self, node: dict, spec: table.NodeSpec, slot: int):
        key = spec.conditioning
        if key:
            return node["inputs"].get(key)
        # Reroute（frontend ノード）: 宣言順で最初のリンク入力。
        for value in node["inputs"].values():
            if isinstance(value, tuple):
                return value
        return None

    # -- テキストフィールド -------------------------------------------
    def _fields_text(self, node_id: str, node: dict, spec: table.NodeSpec) -> str | None:
        """エンコーダ／役割固定ノードのテキスト。

        複数フィールドがある場合、**同じ本文が重複しているときだけ**採用する。
        異なる本文の合成（text_g + text_l 等）は決定的なプロンプトにならないため
        決めない（``docs/decisions.md`` の D-3）。
        """
        texts: list[str] = []
        for name in spec.fields:
            value = node["inputs"].get(name)
            if value is None:
                continue
            text = self._text(value)
            if text:
                texts.append(text)
        if not texts:
            return None
        if len(set(texts)) > 1:
            return None
        self.used.add(node_id)
        return texts[0]

    # -- STRING の解決 ------------------------------------------------
    def _text(self, value, depth: int = 0) -> str | None:
        if depth > _MAX_DEPTH:
            if depth > self._max_depth_seen:
                self._max_depth_seen = depth
            return None
        if isinstance(value, str):
            return value
        if not isinstance(value, tuple):
            return None
        node_id, slot = value
        key = (node_id, slot)
        entry = self._text_memo.get(key)
        if entry is not None:
            text, consumed, height = entry
            if depth + height <= _MAX_DEPTH:
                self.used.update(consumed)
                if depth + height > self._max_depth_seen:
                    self._max_depth_seen = depth + height
                return text
        previous_max = self._max_depth_seen
        self._max_depth_seen = max(previous_max, depth)
        used_before = set(self.used)
        text = self._text_node(node_id, slot, depth)
        reached = self._max_depth_seen
        height = reached - depth
        if depth + height <= _MAX_DEPTH:
            self._text_memo[key] = (text, frozenset(self.used - used_before), height)
        self._max_depth_seen = max(previous_max, reached)
        return text

    def _text_node(self, node_id: str, _slot: int, depth: int) -> str | None:
        node = self.graph.nodes.get(node_id)
        if node is None:
            return None
        spec = table.spec_of(node["class_type"])
        if spec is None:
            return None

        if spec.kind == table.TEXT:
            for name in spec.fields:
                raw = node["inputs"].get(name)
                if raw is None:
                    continue
                text = self._text(raw, depth + 1)
                if text is not None:
                    self.used.add(node_id)
                    return text
            return None

        if spec.kind == table.DYNAMIC:
            # ``populated_text`` があるなら、それが実際に符号化された本文である
            # （空文字列も「空として符号化された」という確定した事実）。
            raw = node["inputs"].get("populated_text")
            if isinstance(raw, str):
                self.used.add(node_id)
                return raw
            for name in spec.prefer:
                raw = node["inputs"].get(name)
                if isinstance(raw, str) and raw != "":
                    self.used.add(node_id)
                    return raw
            for name in spec.prefer:
                raw = node["inputs"].get(name)
                if isinstance(raw, tuple):
                    text = self._text(raw, depth + 1)
                    if text is not None:
                        self.used.add(node_id)
                        return text
            return None

        if spec.kind == table.CONCAT:
            return self._concat(node_id, node, spec, depth)

        return None

    def _concat(self, node_id: str, node: dict, spec: table.NodeSpec, depth: int) -> str | None:
        names = self._parts(node, spec)
        values: list[str] = []
        present = False
        for name in names:
            raw = node["inputs"].get(name)
            if raw is None:
                # U-L11: 未接続パーツがある場合は連結全体を未抽出にする。
                if spec.strict_parts:
                    return None
                continue
            text = self._text(raw, depth + 1)
            if text is None:
                # 部品が未解決なら連結結果も決めない（空として捨てない）。
                return None
            present = True
            if text == "" and not spec.strict_parts:
                continue
            values.append(text)
        if not present:
            return None
        delimiter = self._delimiter(node, spec, depth)
        if delimiter is None:
            return None
        self.used.add(node_id)
        # 全部が空文字列なら「空として確定した連結結果」を返す（未解決とは違う）。
        return delimiter.join(values)

    @staticmethod
    def _parts(node: dict, spec: table.NodeSpec) -> list[str]:
        if spec.parts:
            return list(spec.parts)
        if not spec.parts_pattern:
            return []
        pattern = re.compile(spec.parts_pattern)
        names = [name for name in node["inputs"] if pattern.match(name)]
        if spec.parts_sort == "numeric":
            names.sort(key=lambda name: int(m.group()) if (m := re.search(r"\d+", name)) else 0)
        else:
            names.sort()
        return names

    def _delimiter(self, node: dict, spec: table.NodeSpec, depth: int = 0) -> str | None:
        key = spec.delimiter_field
        if not key:
            return spec.default_delimiter
        raw = node["inputs"].get(key)
        if isinstance(raw, tuple):
            # 深さを引き継ぐ（0 に戻すと区切り入力の循環で上限が効かない）。
            text = self._text(raw, depth + 1)
            if text is None:
                # 区切りが未解決（循環・未対応ノード等）なら連結結果も決めない。
                return None
            raw = text
        if isinstance(raw, str):
            # 明示された区切り（空文字列を含む）をそのまま使う。
            # 未指定（キーが無い）のときだけ既定値に落とす。
            if spec.class_type == "Text Concatenate (JPS)":
                return NAMED_DELIMITERS.get(raw.lower(), raw)
            return raw
        return spec.default_delimiter

    # -- 未接続テキスト -----------------------------------------------
    def _unconnected(self) -> list[str]:
        text_kinds = {table.ENCODER, table.ENCODER_PORTS, table.ROLE_TEXT, table.TEXT,
                      table.DYNAMIC, table.CONCAT}
        out: list[str] = []
        seen: set[str] = set()
        for node_id in sorted(self.graph.nodes, key=node_id_key):
            if node_id in self.used:
                continue
            node = self.graph.nodes[node_id]
            spec = table.spec_of(node["class_type"])
            if spec is None or spec.kind not in text_kinds:
                continue
            saved = set(self.used)
            texts = self._texts_of_node(node, spec)
            self.used = saved
            for text in texts:
                if text and text not in seen:
                    seen.add(text)
                    out.append(text)
        return out

    def _texts_of_node(self, node: dict, spec: table.NodeSpec) -> list[str]:
        """1ノードから取れる本文（複数フィールドは全て。役割が決まらない本文の一覧用）。"""
        texts: list[str] = []
        if spec.kind == table.CONCAT:
            names = self._parts(node, spec)
            values: list[str] = []
            for name in names:
                raw = node["inputs"].get(name)
                if raw is None:
                    continue
                text = self._text(raw)
                if text is None:
                    return []
                if text:
                    values.append(text)
            if not values:
                return []
            delimiter = self._delimiter(node, spec, 0)
            return [] if delimiter is None else [delimiter.join(values)]
        if spec.kind == table.DYNAMIC:
            raw = node["inputs"].get("populated_text")
            if isinstance(raw, str):
                return [raw] if raw else []
            for name in spec.prefer:
                raw = node["inputs"].get(name)
                if isinstance(raw, str) and raw != "":
                    return [raw]
                if isinstance(raw, tuple):
                    text = self._text(raw)
                    if text:
                        return [text]
            return []
        for name in spec.fields:
            raw = node["inputs"].get(name)
            if raw is None:
                continue
            text = self._text(raw)
            if text:
                texts.append(text)
        return texts
