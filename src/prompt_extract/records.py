"""レコード群（REQ-L1 の入力）。

fast_meta（checkImageMetadata）の ``RecordView`` と同じ情報を持つ:
keyword・本文・由来 Source。本ライブラリは画像を読まないため、この構造が
入力の唯一の形である。標準ライブラリ以外の依存を持たない。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable


#: fast_meta の ``Source`` と同じ名前（文字列で受ける）。
#: 値の集合は fast_meta v2.3.0 の ``Source`` 列挙に一致する。
SOURCES = frozenset({
    "PngText",
    "PngExif",
    "PngXmp",
    "PngStealth",
    "JpegExif",
    "JpegXmp",
    "JpegComment",
    "JpegIptc",
    "WebpExif",
    "WebpXmp",
    "TiffXmp",
    "PngUnproven",
    "C2pa",
    "Trailing",
})

#: XMP 由来の Source（REQ-6.7：振り分け対象外）。
XMP_SOURCES = frozenset({"PngXmp", "JpegXmp", "WebpXmp", "TiffXmp"})

#: ``parameters`` レコードが届き得る Source（REQ-6.1 の表と REQ-6.7）。
PNG_PARAMETERS_SOURCES = frozenset({"PngText", "Trailing", "PngUnproven"})


@dataclass(frozen=True)
class Record:
    """1件のレコード。keyword は無い場合がある（Exif の一部など）。"""

    source: str
    body: str
    keyword: str | None = None
    #: fast_meta の ``detail``（JPEG COM の A1111 マーカー等）。判定には使わない。
    detail: str | None = None
    #: fast_meta の ``label``（表示用）。判定には使わない。
    label: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.source, str) or not self.source:
            raise ValueError("record source must be a non-empty string")
        if not isinstance(self.body, str):
            raise TypeError("record body must be a string (fast_meta returns text)")

    @property
    def is_xmp(self) -> bool:
        return self.source in XMP_SOURCES


def coerce(records: Iterable[Record | dict]) -> tuple[Record, ...]:
    """``Record`` と dict の列を受け取り、``Record`` の列にする。"""
    out: list[Record] = []
    for item in records:
        if isinstance(item, Record):
            out.append(item)
        elif isinstance(item, dict):
            out.append(Record(
                source=item["source"],
                body=item["body"],
                keyword=item.get("keyword"),
                detail=item.get("detail"),
                label=item.get("label"),
            ))
        else:
            raise TypeError(f"unsupported record type: {type(item)!r}")
    return tuple(out)
