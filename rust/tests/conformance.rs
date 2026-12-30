//! フィクスチャ全件の適合（REQ-L13）。1 件でも不一致なら失敗。

#[test]
fn all_fixtures_pass() {
    let (total, failures) = prompt_extract::conformance::run(&prompt_extract::conformance::default_dir());
    assert!(total > 0, "no fixtures found");
    assert!(failures.is_empty(), "{}", failures.join("\n\n"));
}
