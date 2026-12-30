"""フィクスチャを組み立てる（``tools/fixture_manifest.json`` → ``fixtures/*.json``）。

実画像やレコードの採取物はリポジトリに入れない。マニフェストには各ケースの
入力レコード（``inline_records``）だけを持ち、このスクリプトが抽出を実行して
期待値を生成する。``fixtures/`` の期待値は常に実装から再生成できる。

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
from prompt_extract.extract import extract_dict  # noqa: E402
from prompt_extract.records import SOURCES, Record  # noqa: E402

MANIFEST = Path(__file__).resolve().parent / "fixture_manifest.json"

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

#: keyword ごとに届き得る Source（flat.py の振り分け規則に合わせる）。
#: None（keyword 無しの生レコード）はどの Source でも許す。
ALLOWED_SOURCES_BY_KEYWORD = {
    "Comment": {"PngText"},
    "Description": {"PngText"},
    "invokeai_metadata": {"PngText", "Trailing", "PngUnproven"},
    "parameters": {"PngText", "Trailing", "PngUnproven"},
    "UserComment": {"PngExif", "JpegExif", "WebpExif"},
    "ImageDescription": {"PngExif", "JpegExif", "WebpExif"},
    "Model": {"PngExif", "JpegExif", "WebpExif"},
    "prompt": {"PngText", "Trailing", "PngUnproven"},
    "workflow": {"PngText", "Trailing", "PngUnproven"},
}


def _records_from_inline(entry: dict) -> list[Record]:
    """インラインのレコード列。source の typo・未知キー・欠落キー・
    組み合わせの不整合は黙って通さない。"""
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
        if keyword is not None:
            allowed = ALLOWED_SOURCES_BY_KEYWORD.get(keyword, set())
            if source not in allowed:
                raise SystemExit(
                    f"inline_records: source {source!r} cannot carry keyword {keyword!r}"
                )
        out.append(Record(source=source, keyword=keyword, body=body))
    return out


def build(entry: dict) -> dict:
    records = _records_from_inline(entry)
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
    changed = []
    for entry in manifest["fixtures"]:
        fixture = build(entry)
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
