//! 共通 pos/neg 抽出ライブラリ（Rust 実装）。
//!
//! 仕様: `docs/prompt-extract-library-spec.md`。Python 実装
//! `src/prompt_extract/` と同じ意味論を、同じフィクスチャ集で検証する。

pub mod conformance;
pub mod extract;
pub mod flat;
pub mod graph;
pub mod records;
pub mod resolver;
pub mod table;
pub mod version;

pub use extract::{extract, extract_dict, extract_with, ExtractionResult};
pub use records::Record;
pub use version::SEMANTICS_VERSION;
