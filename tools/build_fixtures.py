"""フィクスチャを組み立てる（Phase 0 の採取物 → fixtures/*.json）。

採取元（実画像・fast_meta のレコードダンプ）はリポジトリに入れない。このスクリプトは
「どの実サンプルの、どのレコードを、どう縮約して入れたか」を再現するために置く。

使い方::

    python3 tools/build_fixtures.py            # fixtures/ を書き出す
    python3 tools/build_fixtures.py --check    # 既存と一致するかだけ見る

``--check`` は書き込まずに差分の有無を報告する（フィクスチャが実装から勝手に
書き換わっていないことの確認に使う）。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from prompt_extract import SEMANTICS_VERSION  # noqa: E402
from prompt_extract import table  # noqa: E402
from prompt_extract.extract import extract_dict  # noqa: E402
from prompt_extract.records import SOURCES, Record  # noqa: E402

MANIFEST = Path(__file__).resolve().parent / "fixture_manifest.json"
DUMPS = [Path("/tmp/cand2.jsonl"), Path("/tmp/pick_flat.jsonl"), Path("/tmp/dl_hits.jsonl")]
IMPORTER_DB = Path("/mnt/c/tool/gallery-dl/story.db")
AIMV_FIXTURES = Path("/tmp/aimv_fixtures.json")
LTX_FIXTURES = Path("/tmp/ltx_graphs.json")


# --------------------------------------------------------------------------
# 採取物の読み込み
# --------------------------------------------------------------------------

def _dump_index() -> dict[str, dict]:
    index: dict[str, dict] = {}
    for dump in DUMPS:
        if not dump.exists():
            continue
        with dump.open(encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    record = json.loads(line)
                except ValueError:
                    continue
                index[record["path"]] = record
    return index


def _records_from_dump(entry: dict, index: dict[str, dict]) -> list[Record]:
    record = index.get(entry["path"])
    if record is None:
        raise SystemExit(f"dump has no image: {entry['path']}")
    keep = entry.get("records")
    reduce_kinds = set(entry.get("reduce") or ())
    out: list[Record] = []
    for item in record["records"]:
        if keep is not None and item["keyword"] not in keep:
            continue
        body = item["body"]
        if item["keyword"] in reduce_kinds:
            body = json.dumps(
                reduce_graph(item["keyword"], body, entry.get("reduce_anchor")),
                ensure_ascii=False)
        out.append(Record(source=item["source"], keyword=item["keyword"], body=body))
    return out


def _records_from_asset(entry: dict) -> list[Record]:
    body = Path(entry["asset"]).read_text(encoding="utf-8")
    return [Record(source=entry["source"], keyword=entry["keyword"], body=body)]


def _records_from_aimv(entry: dict) -> list[Record]:
    data = json.loads(AIMV_FIXTURES.read_text(encoding="utf-8"))
    meta = data[entry["aimv"]]
    out: list[Record] = []
    if "parameters" in meta:
        out.append(Record(source="PngText", keyword="parameters", body=meta["parameters"]))
    if "prompt" in meta:
        out.append(Record(source="PngText", keyword="prompt",
                          body=json.dumps(meta["prompt"], ensure_ascii=False)))
    if "workflow" in meta:
        out.append(Record(source="PngText", keyword="workflow",
                          body=json.dumps(meta["workflow"], ensure_ascii=False)))
    return out


def _sidecar_sections(text: str) -> dict[str, str]:
    """サイドカー（fast_meta CLI 出力）をラベル→本文に分ける。

    本文は「次のラベル行の直前まで」で、ファイル末尾の 1 改行は writer が足した
    ものなので落とす（これを残すと prompt_hash が 1 バイトずれる）。
    """
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines = lines[:-1]
    index = [i for i, line in enumerate(lines)
             if line.startswith("--- ") and line.endswith(" ---")]
    sections: dict[str, str] = {}
    for n, i in enumerate(index):
        end = index[n + 1] if n + 1 < len(index) else len(lines)
        sections[lines[i][4:-4]] = "\n".join(lines[i + 1:end])
    return sections


#: サイドカーの見出し → (Source, keyword)。importer/triage の対応表に合わせる。
SIDECAR_LABELS = [
    ("Stable Diffusion (A1111)", "PngText", "parameters"),
    ("EXIF UserComment", "JpegExif", "UserComment"),
    ("EXIF ImageDescription", "JpegExif", "ImageDescription"),
    ("NovelAI [Settings]", "PngText", "Comment"),
    ("NovelAI [Prompt]", "PngText", "Description"),
    ("invokeai_metadata", "PngText", "invokeai_metadata"),
    ("prompt", "PngText", "prompt"),
    ("workflow", "PngText", "workflow"),
]


def _records_from_sidecar(entry: dict) -> list[Record]:
    """importer DB のギャラリーにある実 txt サイドカーからレコード群を作る。"""
    import sqlite3

    spec = entry["sidecar"]
    db = Path(spec.get("db", IMPORTER_DB))
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        row = con.execute("select root_path from galleries where id = ?",
                          (spec["gallery_id"],)).fetchone()
    finally:
        con.close()
    if row is None:
        raise SystemExit(f"no gallery {spec['gallery_id']} in {db}")
    root = row[0].replace("\\", "/")
    if len(root) > 1 and root[1] == ":":
        root = "/mnt/" + root[0].lower() + root[2:]
    path = Path(root) / spec["file"]
    sections = _sidecar_sections(path.read_text(encoding="utf-8", errors="replace"))
    keep = spec.get("sections")
    records: list[Record] = []
    for label, source, keyword in SIDECAR_LABELS:
        if label not in sections:
            continue
        if keep is not None and keyword not in keep:
            continue
        records.append(Record(source=source, keyword=keyword, body=sections[label]))
    return records


_INLINE_KEYS = {"source", "keyword", "body"}

#: レコードの keyword として使う値（flat.py の振り分け対象＋None）。typo を弾く。
KNOWN_RECORD_KEYWORDS = {
    None,
    "Comment",
    "Description",
    "parameters",
    "prompt",
    "workflow",
    "invokeai_metadata",
    "UserComment",
    "ImageDescription",
    "Model",
}


def _records_from_inline(entry: dict) -> list[Record]:
    """インラインのレコード列。source の typo・未知キー・欠落キーは黙って通さない。"""
    raw = entry.get("inline_records")
    if not isinstance(raw, list):
        raise SystemExit("inline_records: must be a list")
    out: list[Record] = []
    for item in raw:
        if not isinstance(item, dict):
            raise SystemExit("inline_records: each record must be an object")
        extra = set(item) - _INLINE_KEYS
        if extra:
            raise SystemExit(f"inline_records: unknown key(s) {sorted(extra)}")
        missing = _INLINE_KEYS - set(item)
        if missing:
            # keyword は null を許すが、キー自体は必須（付け忘れを検出する）。
            raise SystemExit(f"inline_records: missing key(s) {sorted(missing)}")
        source = item["source"]
        if not isinstance(source, str) or source not in SOURCES:
            raise SystemExit(f"inline_records: unknown source {source!r}")
        body = item["body"]
        if not isinstance(body, str):
            raise SystemExit("inline_records: body must be a string")
        keyword = item["keyword"]
        if keyword is not None and not isinstance(keyword, str):
            raise SystemExit("inline_records: keyword must be a string or null")
        if keyword not in KNOWN_RECORD_KEYWORDS:
            raise SystemExit(f"inline_records: unknown keyword {keyword!r}")
        out.append(Record(source=source, keyword=keyword, body=body))
    return out


def _records_from_graph(entry: dict) -> list[Record]:
    graph = entry["graph"]
    return [Record(source="PngText", keyword=graph["kind"],
                   body=json.dumps(graph["body"], ensure_ascii=False))]


def _records_from_ltx(entry: dict) -> list[Record]:
    data = json.loads(LTX_FIXTURES.read_text(encoding="utf-8"))
    body = json.dumps(data[entry["ltx"]], ensure_ascii=False)
    return [Record(source="PngText", keyword=entry["kind"], body=body)]


# --------------------------------------------------------------------------
# 縮約（アンカー経路を保つ）
# --------------------------------------------------------------------------

def _api_graph(body: str) -> tuple[dict, dict | None]:
    """生テキスト → (グラフ dict, ラッパの残り)。"""
    obj = json.loads(body)
    inner = obj.get("prompt")
    if isinstance(inner, dict):
        rest = {k: v for k, v in obj.items() if k != "prompt"}
        return inner, rest
    return obj, None


def _reachable_api(graph: dict, anchors: list[str] | None = None) -> set[str]:
    if anchors is None:
        anchors = [nid for nid, node in graph.items()
                   if isinstance(node, dict)
                   and (spec := table.spec_of(node.get("class_type"))) is not None
                   and spec.kind == table.ANCHOR]
    keep: set[str] = set()
    stack = list(anchors)
    while stack:
        node_id = stack.pop()
        if node_id in keep:
            continue
        keep.add(node_id)
        node = graph.get(node_id)
        if not isinstance(node, dict):
            continue
        for value in (node.get("inputs") or {}).values():
            if isinstance(value, list) and len(value) == 2 and isinstance(value[0], str):
                stack.append(value[0])
    return keep


def _reachable_ui(obj: dict) -> tuple[set, set]:
    nodes = obj.get("nodes") or []
    links = obj.get("links") or []
    by_id = {str(node.get("id")): node for node in nodes if isinstance(node, dict)}
    anchors = [nid for nid, node in by_id.items()
               if (spec := table.spec_of(node.get("type"))) is not None
               and spec.kind == table.ANCHOR]
    keep: set[str] = set()
    stack = list(anchors)
    while stack:
        node_id = stack.pop()
        if node_id in keep:
            continue
        keep.add(node_id)
        for link in links:
            if not isinstance(link, list) or len(link) < 5:
                continue
            if str(link[3]) == node_id:
                stack.append(str(link[1]))
    kept_links = {link[0] for link in links
                  if isinstance(link, list) and len(link) >= 5
                  and str(link[1]) in keep and str(link[3]) in keep}
    return keep, kept_links


def reduce_graph(kind: str, body: str, anchor: str | None = None) -> dict | str:
    """アンカーから上流に辿れるノードだけを残す（``anchor`` 指定時はその1本だけ）。"""
    obj = json.loads(body)
    if isinstance(obj.get("nodes"), list):
        keep, kept_links = _reachable_ui(obj)
        reduced = dict(obj)
        reduced["nodes"] = [node for node in obj["nodes"]
                            if isinstance(node, dict) and str(node.get("id")) in keep]
        reduced["links"] = [link for link in obj["links"]
                            if isinstance(link, list) and link and link[0] in kept_links]
        return reduced
    graph, rest = _api_graph(body)
    keep = _reachable_api(graph, [anchor] if anchor else None)
    reduced = {nid: node for nid, node in graph.items() if nid in keep}
    if rest is not None:
        return {**rest, "prompt": reduced}
    return reduced


# --------------------------------------------------------------------------
# 出力
# --------------------------------------------------------------------------

def build(entry: dict, index: dict[str, dict]) -> dict:
    if "dump" in entry:
        records = _records_from_dump(entry, index)
    elif "asset" in entry:
        records = _records_from_asset(entry)
    elif "aimv" in entry:
        records = _records_from_aimv(entry)
    elif "ltx" in entry:
        records = _records_from_ltx(entry)
    elif "graph" in entry:
        records = _records_from_graph(entry)
    elif "inline_records" in entry:
        records = _records_from_inline(entry)
    elif "sidecar" in entry:
        records = _records_from_sidecar(entry)
    else:
        raise SystemExit(f"no source for fixture {entry['case_id']}")

    actual = extract_dict(records)
    if actual["semantics_version"] != SEMANTICS_VERSION:
        raise SystemExit(f"semantics_version mismatch for {entry['case_id']}")
    return {
        "case_id": entry["case_id"],
        "note": entry["note"],
        "origin": entry["origin"],
        "input": {"records": [
            {"source": r.source, "keyword": r.keyword, "body": r.body} for r in records
        ]},
        "expected": actual,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)

    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    index = _dump_index()
    changed = []
    for entry in manifest["fixtures"]:
        fixture = build(entry, index)
        target = ROOT / "fixtures" / entry["dir"] / f"{entry['case_id']}.json"
        payload = json.dumps(fixture, ensure_ascii=False, indent=2) + "\n"
        current = target.read_text(encoding="utf-8") if target.exists() else None
        if current != payload:
            changed.append(target)
            if not args.check:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(payload, encoding="utf-8")
    if args.check:
        if changed:
            print(f"NG   {len(changed)} fixture(s) differ from the manifest build")
            for path in changed:
                print(f"  {path.relative_to(ROOT)}")
            return 1
        print(f"OK   {len(manifest['fixtures'])} fixtures match the manifest build")
        return 0
    print(f"wrote {len(manifest['fixtures'])} fixtures ({len(changed)} changed)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
