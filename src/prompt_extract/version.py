"""抽出意味論の版（REQ-L14）。

抽出結果が変わる変更では必ずこの値を上げる。フィクスチャの ``expected`` と
出力の両方に同じ値が入る（``tests/test_version.py`` が一致を検査する）。
"""

#: 抽出意味論の版。``MAJOR.MINOR.PATCH``。
#: - 0.1.0: 初版（Phase 1）。フラット形式は importer §6.1〜§6.3、ComfyUI は
#:   prompt／workflow 両形式＋テーブル駆動の解決器。
SEMANTICS_VERSION = "0.1.0"
