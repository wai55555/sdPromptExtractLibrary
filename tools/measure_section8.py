"""仕様 §8 の移行前実測（Phase 2）: importer DB と本ライブラリの抽出結果を比べる。

importer DB（既定: ``/mnt/c/tool/gallery-dl/story.db``）を **読み取り専用**で開き、
ページごとに次の両端を突き合わせる。

- 現行: DB に格納済みの抽出結果（``pages.source`` / ``pages.prompt_hash``）
- 移行先: 本ライブラリの ``extract()``（実 txt サイドカーから復元したレコード群）

出力は JSON（集計＋原因別内訳＋代表例）。DB へは書き込まない。

使い方::

    PYTHONPATH=src python3 tools/measure_section8.py --out /tmp/section8.json
"""

from __future__ import annotations

import argparse
import collections
import hashlib
import json
import os
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from prompt_extract import extract, table  # noqa: E402
from prompt_extract.graph import normalize  # noqa: E402
from prompt_extract.records import Record  # noqa: E402
from prompt_extract.resolver import Resolver  # noqa: E402

DEFAULT_DB = "/mnt/c/tool/gallery-dl/story.db"

#: サイドカーの見出し → (Source, keyword)。Phase 1 の測定と同じ対応表。
SIDECAR_LABELS = [
    ("Stable Diffusion (A1111)", "PngText", "parameters"),
    ("EXIF UserComment", "JpegExif", "UserComment"),
    ("EXIF ImageDescription", "JpegExif", "ImageDescription"),
    ("NovelAI [Settings]", "PngText", "Comment"),
    ("NovelAI [Prompt]", "PngText", "Description"),
    ("invokeai_metadata", "PngText", "invokeai_metadata"),
    ("prompt", "PngText", "prompt"),
    ("workflow", "PngText", "workflow"),
    # Stealth は生成元の判定材料にならないが、レコードの有無で source が
    # none/unknown に分かれるため、比較の公平性のために含める。
    ("Stealth PNG Info (Alpha) [stealth_pngcomp]", "PngStealth", None),
]

COMBINE_NODES = ("ConditioningConcat", "ImpactConcatConditionings", "ConditioningCombine")


def to_wsl(path: str) -> str:
    path = path.replace("\\", "/")
    if len(path) > 1 and path[1] == ":":
        return "/mnt/" + path[0].lower() + path[2:]
    return path


def sidecar_sections(text: str) -> dict[str, str]:
    """本文は「次の見出しの直前まで」。末尾の 1 改行は writer のものなので落とす。"""
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines = lines[:-1]
    index = [i for i, line in enumerate(lines)
             if line.startswith("--- ") and line.endswith(" ---")]
    out: dict[str, str] = {}
    for n, i in enumerate(index):
        end = index[n + 1] if n + 1 < len(index) else len(lines)
        out[lines[i][4:-4]] = "\n".join(lines[i + 1:end])
    return out


def prompt_hash(pos: str, neg: str) -> str:
    h = hashlib.sha256()
    h.update(pos.encode("utf-8"))
    h.update(b"\x00")
    h.update(neg.encode("utf-8"))
    return h.hexdigest()


def anchors_of(graph) -> list[str]:
    return [nid for nid, node in graph.nodes.items()
            if (spec := table.spec_of(node["class_type"])) is not None
            and spec.kind == table.ANCHOR]


def upstream(graph, anchor_id: str) -> set[str]:
    seen: set[str] = set()
    stack = [anchor_id]
    while stack:
        nid = stack.pop()
        if nid in seen or nid not in graph.nodes:
            continue
        seen.add(nid)
        for value in graph.nodes[nid]["inputs"].values():
            if isinstance(value, tuple):
                stack.append(value[0])
    return seen


def has_empty_encoder_in_combine(graph) -> bool:
    for nid, node in graph.nodes.items():
        if node["class_type"] not in COMBINE_NODES:
            continue
        for value in node["inputs"].values():
            if not isinstance(value, tuple):
                continue
            target = graph.nodes.get(value[0])
            if target and target["class_type"] == "CLIPTextEncode" \
                    and target["inputs"].get("text") == "":
                return True
    return False


def measure(db_path: str) -> dict:
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    rows = con.execute("""
        select g.id, g.root_path, p.file_name, p.source, p.prompt_hash, p.txt_status
        from pages p join galleries g on g.id = p.gallery_id
        order by p.id
    """).fetchall()
    con.close()

    counts = collections.Counter()
    cause = collections.Counter()
    source_transition = collections.Counter()
    source_transition_all = collections.Counter()
    same_hash_source_diff = collections.Counter()
    examples = collections.defaultdict(list)
    workflow_only = collections.Counter()
    feature = collections.Counter()
    ours_kind = collections.Counter()
    both_un = collections.Counter()
    db_hashes = set()
    our_hashes = set()
    anchor_hist = collections.Counter()
    workflow_pages = collections.Counter()
    workflow_extracted = []
    page_total = 0
    missing_sidecar = 0

    for gid, root, file_name, db_source, db_hash, txt_status in rows:
        page_total += 1
        path = os.path.join(to_wsl(root), os.path.splitext(file_name)[0] + ".txt")
        if not os.path.exists(path):
            missing_sidecar += 1
            continue
        sections = sidecar_sections(open(path, encoding="utf-8", errors="replace").read())
        records = [Record(source=src, keyword=kw, body=sections[label])
                   for label, src, kw in SIDECAR_LABELS if label in sections]
        result = extract(records)
        ours_hash = (prompt_hash(result.pos, result.neg or "")
                     if result.pos is not None else None)
        has_prompt = "prompt" in sections
        has_workflow = "workflow" in sections
        is_workflow_only = has_workflow and not has_prompt

        if is_workflow_only:
            workflow_only["pages"] += 1
            workflow_only["db_extracted" if db_hash else "db_unextracted"] += 1
            workflow_only["ours_extracted" if ours_hash else "ours_unextracted"] += 1
            workflow_extracted.append({"gallery": gid, "file": file_name,
                                       "db_hash": bool(db_hash),
                                       "ours": bool(ours_hash)})

        # 分類
        if db_hash and ours_hash:
            status = "same" if db_hash == ours_hash else "content_changed"
        elif not db_hash and ours_hash:
            status = "newly_extracted"
        elif db_hash and not ours_hash:
            status = "lost"
        else:
            status = "both_unextracted"
        counts[status] += 1
        ours_kind[result.provenance.get("kind") or "none"] += 1
        if db_hash:
            db_hashes.add(db_hash)
        if ours_hash:
            our_hashes.add(ours_hash)
        if status == "both_unextracted":
            both_un[(db_source, result.provenance.get("kind") or "none",
                     result.provenance.get("reason") or "-")] += 1
        source_transition_all[f"{db_source}->{result.source}"] += 1
        if status == "same" and db_source != result.source:
            same_hash_source_diff[f"{db_source}->{result.source}"] += 1
        if status in ("same", "both_unextracted"):
            continue

        graph = None
        for record in records:
            if record.keyword == "prompt":
                graph = normalize("prompt", record.body)
                break
        if graph is None and has_workflow:
            for record in records:
                if record.keyword == "workflow":
                    graph = normalize("workflow", record.body)
                    break

        anchor_ids = anchors_of(graph) if graph is not None else []
        combine_up = False
        empty_enc = False
        if graph is not None:
            for aid in anchor_ids:
                if any(graph.nodes[x]["class_type"] in COMBINE_NODES
                       for x in upstream(graph, aid) if x in graph.nodes):
                    combine_up = True
            empty_enc = has_empty_encoder_in_combine(graph)

        if status == "newly_extracted":
            if is_workflow_only:
                reason = "workflow_only"
            elif result.provenance.get("kind") == "comfyui.workflow":
                reason = "workflow_used_prompt_unusable"
            elif combine_up and empty_enc:
                reason = "u_l6_u_l10_combine_empty_encoder"
            elif combine_up:
                reason = "u_l6_combine"
            elif result.provenance.get("kind") == "comfyui.parameters_fallback":
                reason = "parameters_fallback"
            elif len(anchor_ids) > 1:
                reason = "multi_anchor_agree"
            else:
                reason = "other_widening"
                # 「その他」の内訳（該当ページに含まれる機能。重複カウント）
                classes = {n["class_type"] for n in graph.nodes.values()} if graph else set()
                if "Efficient Loader" in classes or "KSampler (Efficient)" in classes:
                    feature["efficient_loader"] += 1
                if any(c and c.endswith("(JPS)") for c in classes):
                    feature["jps"] += 1
                if "KSampler //Inspire" in classes:
                    feature["ksampler_inspire"] += 1
                if "CR Combine Prompt" in classes:
                    feature["cr_combine_prompt"] += 1
                if "ImpactWildcardProcessor" in classes:
                    feature["wildcard"] += 1
                if "CLIPTextEncodeWithWeight //Inspire" in classes:
                    feature["clip_encode_with_weight"] += 1
                if not ({"Efficient Loader", "KSampler (Efficient)", "KSampler //Inspire",
                         "CR Combine Prompt", "ImpactWildcardProcessor"} & classes) \
                        and not any(c and c.endswith("(JPS)") for c in classes):
                    feature["unclassified"] += 1
        else:
            reason = "content_changed" if status == "content_changed" else "lost"
        cause[reason] += 1
        anchor_hist[len(anchor_ids)] += 1
        if has_workflow and not has_prompt:
            workflow_pages["only_workflow"] += 1
        elif has_workflow and not has_prompt:
            pass
        source_transition[f"{db_source}->{result.source}"] += 1
        if len(examples[reason]) < 3:
            examples[reason].append({
                "gallery": gid, "file": file_name,
                "db_source": db_source, "db_hash": (db_hash or "")[:16],
                "ours_source": result.source, "ours_kind": result.provenance.get("kind"),
                "anchors": len(anchor_ids),
            })

    return {
        "pages": page_total,
        "missing_sidecar": missing_sidecar,
        "counts": dict(counts),
        "cause": dict(cause),
        "source_transition": dict(source_transition),
        "source_transition_all": dict(source_transition_all),
        "same_hash_source_diff": dict(same_hash_source_diff),
        "examples": {k: v for k, v in examples.items()},
        "workflow_only": dict(workflow_only),
        "feature_other": dict(feature),
        "anchor_hist_changed": dict(anchor_hist),
        "workflow_pages": dict(workflow_pages),
        "ours_kind": dict(ours_kind),
        "both_unextracted_breakdown": {f"{a}|{b}|{c}": v for (a, b, c), v in both_un.items()},
        "distinct_hashes": {"db": len(db_hashes), "ours": len(our_hashes)},
        "workflow_extracted_pages": workflow_extracted,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="§8 pre-migration measurement")
    parser.add_argument("--db", default=DEFAULT_DB)
    parser.add_argument("--out", default="/tmp/section8.json")
    args = parser.parse_args(argv)
    result = measure(args.db)
    Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "workflow_extracted_pages"},
                     ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
