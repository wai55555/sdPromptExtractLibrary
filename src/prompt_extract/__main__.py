"""``python -m prompt_extract`` の入口。

サブコマンド:

- ``conformance [ディレクトリ] [-v]`` … フィクスチャ適合ランナー（REQ-L13）
"""

from __future__ import annotations

import sys

from .conformance import main as conformance_main

USAGE = "usage: python -m prompt_extract conformance [fixtures_dir] [-v]\n"


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help"):
        sys.stderr.write(USAGE)
        return 0 if argv else 2
    command, rest = argv[0], argv[1:]
    if command == "conformance":
        return conformance_main(rest)
    sys.stderr.write(f"unknown command: {command}\n{USAGE}")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
