"""共通 pos/neg 抽出ライブラリ（Python 実装）。

仕様：``docs/prompt-extract-library-spec.md``（REQ-L1〜REQ-L14）。

層の位置（REQ-L1）：本パッケージは画像メタデータ読み取り層の**上位の解釈層**である。
入力はレコード群（keyword と本文の組、および由来 Source）であり、
画像ファイルの読み取り・チャンク解析は行わない。

利用例::

    from prompt_extract import Record, extract

    result = extract([
        Record(source="PngText", keyword="Description", body="1girl, solo"),
        Record(source="PngText", keyword="Comment", body='{"prompt": "...", "uc": "..."}'),
    ])
    result.status           # 'extracted' / 'unextracted'
    result.pos              # 原文のままの pos（未抽出は None）
    result.semantics_version
"""

from .extract import extract, extract_dict
from .records import Record
from .version import SEMANTICS_VERSION

__all__ = ["Record", "extract", "extract_dict", "SEMANTICS_VERSION"]
__version__ = "0.2.6"
