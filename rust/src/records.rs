//! レコード群（REQ-L1 の入力）。fast_meta の `RecordView` と同じ情報を持つ。

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Record {
    pub source: String,
    pub body: String,
    pub keyword: Option<String>,
}

impl Record {
    pub fn new(source: impl Into<String>, body: impl Into<String>, keyword: Option<&str>) -> Self {
        Self {
            source: source.into(),
            body: body.into(),
            keyword: keyword.map(ToString::to_string),
        }
    }

    /// XMP 由来の Source（REQ-6.7: 振り分け対象外）。
    pub fn is_xmp(&self) -> bool {
        matches!(self.source.as_str(), "PngXmp" | "JpegXmp" | "WebpXmp" | "TiffXmp")
    }
}

/// ``parameters`` レコードが届き得る Source（REQ-6.1 の表と REQ-6.7）。
pub fn is_png_parameters_source(source: &str) -> bool {
    matches!(source, "PngText" | "Trailing" | "PngUnproven")
}

pub fn is_exif_source(source: &str) -> bool {
    matches!(source, "PngExif" | "JpegExif" | "WebpExif")
}
