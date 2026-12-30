"""抽出の入口（REQ-L2・REQ-L4）。

レコード群を受け取り、生成元の判定と pos/neg の抽出を行う。1件の失敗（壊れた
JSON、辿りの不成立）で例外を投げない。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

from . import flat
from .flat import A1111, COMFYUI, ERROR, INVOKEAI, NONE, NOVELAI, PRIORITY, SWARMUI, UNKNOWN
from .graph import Graph, normalize
from .records import Record, coerce
from .resolver import GraphResolution, Resolver
from .version import SEMANTICS_VERSION

EXTRACTED = "extracted"
UNEXTRACTED = "unextracted"


@dataclass
class ExtractionResult:
    """抽出結果（仕様 §1.3 の出力構造）。

    ``pos`` が ``None`` のときだけ未抽出（空文字列と混同しない）。
    """

    source: str
    pos: str | None
    neg: str | None
    status: str
    provenance: dict
    unconnected_texts: list[str] = field(default_factory=list)
    semantics_version: str = SEMANTICS_VERSION

    def as_dict(self) -> dict:
        return {
            "source": self.source,
            "pos": self.pos,
            "neg": self.neg,
            "status": self.status,
            "provenance": self.provenance,
            "unconnected_texts": list(self.unconnected_texts),
            "semantics_version": self.semantics_version,
        }


def _result(source: str, pos: str | None, neg: str | None, provenance: dict,
            unconnected: list[str] | None = None) -> ExtractionResult:
    extracted = pos is not None
    return ExtractionResult(
        source=source,
        pos=pos,
        neg=(neg or "") if extracted else None,
        status=EXTRACTED if extracted else UNEXTRACTED,
        provenance=provenance,
        unconnected_texts=list(unconnected or ()),
    )


def _graph_candidate(kind: str, body: str) -> tuple[Graph | None, GraphResolution | None]:
    graph = normalize(kind, body)
    if graph is None:
        return None, None
    resolution = Resolver(graph).resolve()
    return graph, resolution


def _comfyui(candidates: flat.Candidates) -> ExtractionResult | None:
    """ComfyUI 候補を優先順（prompt → workflow）に試し、フォールバックも扱う。"""
    unconnected: list[str] = []
    anchors_detail: list[dict] = []
    reason = "no_graph"
    attempted: list[str] = []
    for kind, body in candidates.comfy_graphs:
        graph, resolution = _graph_candidate(kind, body)
        if graph is None or resolution is None:
            continue
        attempted.append("comfyui." + kind)
        # 候補ごとの未接続テキスト（採用した候補のものだけを返す）。
        local_unconnected = list(resolution.unconnected)
        for text in local_unconnected:
            if text not in unconnected:
                unconnected.append(text)
        for anchor in resolution.anchors:
            detail = anchor.as_dict()
            if detail not in anchors_detail:
                anchors_detail.append(detail)
        if resolution.extracted:
            provenance: dict = {"kind": "comfyui." + kind}
            if len(resolution.anchors) > 1:
                provenance["anchors"] = [a.as_dict() for a in resolution.anchors]
            return _result(COMFYUI, resolution.pos, resolution.neg, provenance,
                           local_unconnected)
        reason = resolution.reason or "no_text"

    # グラフから1件も取れない場合に限り `parameters` を A1111 形式として解釈する
    # （REQ-L11）。ComfyUI の候補自体が無いページはフォールバックの対象外
    # （その場合は通常の A1111 抽出として扱う）。取れた場合は併記しない。
    fallback = candidates.fallback_parameters()
    if COMFYUI in candidates.detected and fallback is not None:
        pos, neg = flat.split_a1111(fallback)
        if pos:
            return _result(COMFYUI, pos, neg, {"kind": "comfyui.parameters_fallback"},
                           unconnected)

    if not candidates.comfy_graphs:
        # `prompt`/`workflow` キーはあるが JSON として読めない（NaN を含む等）。
        if any(note.endswith("-not-json") for note in candidates.notes):
            kind = "prompt" if "prompt-not-json" in candidates.notes else "workflow"
            return _result(COMFYUI, None, None,
                           {"kind": "comfyui." + kind, "reason": "unparsable"}, unconnected)
        return None
    if attempted:
        kind = attempted[0].split(".", 1)[1]
    else:
        # 正規化できなかった候補の kind をそのまま使う（prompt と誤表示しない）。
        kind = candidates.comfy_graphs[0][0]
    provenance = {"kind": "comfyui." + kind, "reason": reason}
    if len(anchors_detail) > 1:
        provenance["anchors"] = anchors_detail
    return _result(COMFYUI, None, None, provenance, unconnected)


def extract(records: Iterable[Record | dict], read_error: bool = False) -> ExtractionResult:
    """レコード群から pos/neg を抽出する。

    :param records: レコード群（``Record`` または同じキーを持つ dict の列）
    :param read_error: 画像の読み取り自体に失敗した場合に True（``source='error'``）
    """
    items = coerce(records)
    if read_error:
        return _result(ERROR, None, None, {"kind": "error", "reason": "read_error"})
    if not items:
        return _result(NONE, None, None, {"kind": "none"})

    candidates = flat.collect(items)

    # 優先順位（仕様 §3）: NovelAI → ComfyUI → A1111 → SwarmUI → InvokeAI。
    if candidates.novelai:
        pos, neg = candidates.novelai[0]
        kind = "novelai.comment_uc" if neg else "novelai.comment_prompt"
        return _result(NOVELAI, pos, neg, {"kind": kind})

    comfy = _comfyui(candidates)
    if comfy is not None and comfy.status == EXTRACTED:
        return comfy

    if candidates.a1111:
        pos, neg = flat.split_a1111(candidates.a1111[0])
        if pos:
            return _result(A1111, pos, neg, {"kind": "a1111.parameters"})

    if candidates.swarmui:
        pos, neg = candidates.swarmui[0]
        return _result(SWARMUI, pos, neg, {"kind": "swarmui.sui_image_params"})

    if candidates.invokeai:
        pos, neg = candidates.invokeai[0]
        return _result(INVOKEAI, pos, neg, {"kind": "invokeai.invokeai_metadata"})

    # pos を採用して `unknown` として取り込む唯一の経路（仕様 §3）。
    if candidates.description and not candidates.detected:
        return _result(UNKNOWN, candidates.description, "", {"kind": "unknown.description"})

    if comfy is not None:
        return comfy

    detected = [name for name in PRIORITY if name in candidates.detected]
    if detected:
        return _result(detected[0], None, None, {"kind": detected[0], "reason": "no_pos"})
    return _result(UNKNOWN, None, None, {"kind": "unknown", "reason": "no_pos"})


def extract_dict(records: Iterable[Record | dict], read_error: bool = False) -> dict:
    """``extract`` の結果を仕様 §1.3 の dict 構造で返す。"""
    return extract(records, read_error=read_error).as_dict()
