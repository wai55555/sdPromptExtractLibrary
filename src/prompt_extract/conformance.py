"""フィクスチャ適合ランナー（REQ-L13）。

``fixtures/`` 配下の JSON を全部読み、Python 実装の出力が ``expected`` と
完全一致するかを検査する。1件でも不一致があればその実装はその版の意味論に
適合していない（終了コード 1）。

使い方::

    python -m prompt_extract conformance            # 全件
    python -m prompt_extract conformance -v         # 不一致の詳細
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .extract import extract, extract_dict
from .records import Record
from .version import SEMANTICS_VERSION

FIXTURE_KEYS = {"case_id", "input", "expected"}
OUTPUT_KEYS = {
    "source", "pos", "neg", "status", "provenance", "unconnected_texts", "semantics_version",
}


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def fixture_dir() -> Path:
    return repo_root() / "fixtures"


def load_fixtures(directory: Path | None = None) -> list[tuple[Path, dict]]:
    base = directory or fixture_dir()
    files = sorted(base.rglob("*.json"))
    out: list[tuple[Path, dict]] = []
    for path in files:
        with path.open(encoding="utf-8") as handle:
            out.append((path, json.load(handle)))
    return out


def _diff(expected: dict, actual: dict) -> list[str]:
    problems: list[str] = []
    for key in sorted(OUTPUT_KEYS):
        if expected.get(key) != actual.get(key):
            problems.append(
                f"  {key}:\n    expected: {json.dumps(expected.get(key), ensure_ascii=False)}"
                f"\n    actual:   {json.dumps(actual.get(key), ensure_ascii=False)}"
            )
    extra = set(expected) - OUTPUT_KEYS
    if extra:
        problems.append(f"  expected has unknown keys: {sorted(extra)}")
    return problems


def run(directory: Path | None = None, verbose: bool = False) -> tuple[int, list[str]]:
    failures: list[str] = []
    fixtures = load_fixtures(directory)
    if not fixtures:
        return 0, ["no fixtures found"]

    for path, fixture in fixtures:
        case_id = fixture.get("case_id")
        stem = path.stem
        if case_id != stem:
            failures.append(f"{path.name}: case_id {case_id!r} does not match file stem {stem!r}")
            continue
        missing = FIXTURE_KEYS - set(fixture)
        if missing:
            failures.append(f"{path.name}: missing keys {sorted(missing)}")
            continue
        expected = fixture["expected"]
        actual = extract_dict([Record(**record) for record in fixture["input"]["records"]])
        problems = _diff(expected, actual)
        if problems:
            header = f"{path.name} ({fixture.get('note', '')})"
            failures.append(header + "\n" + "\n".join(problems))
        elif verbose:
            print(f"ok   {path.name}")

    return len(fixtures), failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="fixture conformance runner")
    parser.add_argument("directory", nargs="?", default=None)
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    directory = Path(args.directory) if args.directory else None
    total, failures = run(directory, verbose=args.verbose)
    if total == 0:
        print(f"NG   semantics_version={SEMANTICS_VERSION}: {failures[0]}")
        return 1
    if failures:
        print(f"NG   {len(failures)}/{total} fixture(s) failed (semantics_version={SEMANTICS_VERSION})")
        for failure in failures:
            print(failure)
        return 1
    print(f"OK   {total}/{total} fixtures passed (semantics_version={SEMANTICS_VERSION})")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
