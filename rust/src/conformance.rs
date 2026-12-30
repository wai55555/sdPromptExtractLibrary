//! フィクスチャ適合ランナー（REQ-L13）。`fixtures/` の JSON を全部読み、
//! 本実装の出力が `expected` と完全一致するかを検査する。

use std::path::{Path, PathBuf};

use serde_json::Value;

use crate::extract::extract_dict;
use crate::records::Record;
use crate::version::SEMANTICS_VERSION;

fn collect_json(dir: &Path, out: &mut Vec<PathBuf>) {
    let Ok(entries) = std::fs::read_dir(dir) else {
        return;
    };
    let mut paths: Vec<PathBuf> = entries
        .filter_map(|entry| entry.ok().map(|entry| entry.path()))
        .collect();
    paths.sort();
    for path in paths {
        if path.is_dir() {
            collect_json(&path, out);
        } else if path.extension().and_then(|ext| ext.to_str()) == Some("json") {
            out.push(path);
        }
    }
}

fn record_from(value: &Value) -> Option<Record> {
    Some(Record {
        source: value.get("source")?.as_str()?.to_string(),
        keyword: value
            .get("keyword")
            .and_then(Value::as_str)
            .map(ToString::to_string),
        body: value.get("body")?.as_str()?.to_string(),
    })
}

/// ``fixtures/`` を全部通す。戻り値は (件数, 不一致の説明)。
pub fn run(dir: &Path) -> (usize, Vec<String>) {
    let mut files = Vec::new();
    collect_json(dir, &mut files);
    if files.is_empty() {
        return (0, vec![format!("no fixtures found in {}", dir.display())]);
    }
    let mut failures = Vec::new();
    for path in &files {
        let Ok(text) = std::fs::read_to_string(path) else {
            failures.push(format!("{}: cannot read", path.display()));
            continue;
        };
        let Ok(fixture) = serde_json::from_str::<Value>(&text) else {
            failures.push(format!("{}: cannot parse", path.display()));
            continue;
        };
        let expected = fixture.get("expected").cloned().unwrap_or(Value::Null);
        let records: Vec<Record> = fixture
            .get("input")
            .and_then(|input| input.get("records"))
            .and_then(Value::as_array)
            .map(|items| items.iter().filter_map(record_from).collect())
            .unwrap_or_default();
        let actual = extract_dict(&records);
        if actual != expected {
            let mut lines = vec![format!("{}:", path.display())];
            for key in [
                "source",
                "pos",
                "neg",
                "status",
                "provenance",
                "unconnected_texts",
                "semantics_version",
            ] {
                let want = expected.get(key).cloned().unwrap_or(Value::Null);
                let got = actual.get(key).cloned().unwrap_or(Value::Null);
                if want != got {
                    lines.push(format!("  {key}:\n    expected: {want}\n    actual:   {got}"));
                }
            }
            failures.push(lines.join("\n"));
        }
    }
    (files.len(), failures)
}

/// 既定の fixtures ディレクトリ（リポジトリ直下）。
pub fn default_dir() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR"))
        .parent()
        .expect("repo root")
        .join("fixtures")
}

pub fn semantics_version() -> &'static str {
    SEMANTICS_VERSION
}
