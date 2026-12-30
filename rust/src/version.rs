//! 抽出意味論の版（REQ-L14）。抽出結果が変わる変更では必ず上げる。

/// Phase 1 初版 0.1.0。Phase 2 の移行（841 ページが変わる）で 0.2.0（D-18）、U-L12 で 0.2.1（D-19）、JPEG COM の NovelAI JSON 対応で 0.2.2（D-30）、境界修正で 0.2.3（D-31）、区切り循環・JSON 境界の追加修正で 0.2.4（D-32）、JPEG COM の JSON 横展開と評価最適化で 0.2.5（D-33）。
pub const SEMANTICS_VERSION: &str = "0.2.5";
