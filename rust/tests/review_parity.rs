//! レビュー指摘の回帰テスト（公開 API 経由）: 深いネスト・JSON の厳密さ・パック形式。

use prompt_extract::{extract, Record};

fn jpeg_com(body: &str) -> Vec<Record> {
    vec![Record::new("JpegComment", body, None)]
}

#[test]
fn deeply_nested_json_does_not_panic_and_is_unextracted() {
    let mut body = String::from(r#"{"prompt":"p","uc":"n","steps":1,"x":"#);
    body.push_str(&"[".repeat(10_000));
    body.push_str(&"]".repeat(10_000));
    body.push('}');
    let result = extract(&jpeg_com(&body));
    assert_eq!(result.status, "unextracted");
    assert!(result.pos.is_none());
}

#[test]
fn deeply_nested_json_in_prompt_is_unextracted() {
    let mut body = String::from(r#"{"1":{"class_type":"KSampler","inputs":{"positive":"#);
    body.push_str(&"[".repeat(10_000));
    body.push_str(&"]".repeat(10_000));
    body.push_str("}}}");
    let result = extract(&[Record::new("PngText", body, Some("prompt"))]);
    assert_eq!(result.status, "unextracted");
    assert!(result.pos.is_none());
}

#[test]
fn pack_form_is_used_when_top_level_prompt_is_empty() {
    let body = r#"{"prompt":"","uc":"top","Comment":"{\"prompt\":\"nested\",\"uc\":\"n\"}","Description":"desc"}"#;
    let result = extract(&jpeg_com(body));
    assert_eq!(result.source, "novelai");
    assert_eq!(result.pos.as_deref(), Some("desc"));
    assert_eq!(result.neg.as_deref(), Some("n"));
}

#[test]
fn non_finite_number_is_rejected() {
    let result = extract(&jpeg_com(r#"{"steps": 1e999, "scale": 1}"#));
    assert_eq!(result.source, "unknown");
    assert!(result.pos.is_none());
}

#[test]
fn lone_surrogate_is_rejected() {
    let result = extract(&jpeg_com(r#"{"prompt":"\ud800","uc":"n"}"#));
    assert_eq!(result.source, "unknown");
    assert!(result.pos.is_none());
}

#[test]
fn non_json_whitespace_prefix_is_rejected() {
    let result = extract(&jpeg_com("\u{1c}{\"prompt\":\"p\",\"uc\":\"n\",\"steps\":1,\"seed\":2}"));
    assert_eq!(result.source, "unknown");
    assert!(result.pos.is_none());
}
