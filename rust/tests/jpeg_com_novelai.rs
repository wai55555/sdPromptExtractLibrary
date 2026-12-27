//! JPEG COM（0xFE）の NovelAI 設定 JSON 対応（公開 API 経由）。

use prompt_extract::{extract, Record};

fn jpeg_com(body: &str) -> Vec<Record> {
    vec![Record::new("JpegComment", body, None)]
}

#[test]
fn novelai_json_in_jpeg_comment_is_extracted() {
    let body = r#"{"prompt": "synthetic pos", "uc": "synthetic neg", "steps": 28, "scale": 5.1}"#;
    let result = extract(&jpeg_com(body));
    assert_eq!(result.source, "novelai");
    assert_eq!(result.pos.as_deref(), Some("synthetic pos"));
    assert_eq!(result.neg.as_deref(), Some("synthetic neg"));
    assert_eq!(result.provenance["kind"], "novelai.comment_uc");
}

#[test]
fn novelai_json_without_prompt_is_detected_but_unextracted() {
    let result = extract(&jpeg_com(r#"{"uc": "synthetic neg", "steps": 28}"#));
    assert_eq!(result.source, "novelai");
    assert_eq!(result.status, "unextracted");
    assert!(result.pos.is_none());
}

#[test]
fn non_novelai_json_in_jpeg_comment_is_not_extracted() {
    let result = extract(&jpeg_com(r#"{"foo": "bar"}"#));
    assert_eq!(result.source, "unknown");
    assert!(result.pos.is_none());
}

#[test]
fn single_setting_key_json_in_jpeg_comment_is_not_novelai() {
    let result = extract(&jpeg_com(r#"{"steps": 20}"#));
    assert_eq!(result.source, "unknown");
    assert!(result.pos.is_none());
}

#[test]
fn plain_text_in_jpeg_comment_is_not_novelai() {
    let result = extract(&jpeg_com("made with some image editor"));
    assert_eq!(result.source, "unknown");
    assert!(result.pos.is_none());
}

#[test]
fn novelai_pack_form_in_jpeg_comment_is_extracted() {
    let body = r#"{"Comment": "{\"prompt\": \"nested prompt\", \"uc\": \"nested uc\"}", "Description": "pack desc"}"#;
    let result = extract(&jpeg_com(body));
    assert_eq!(result.source, "novelai");
    assert_eq!(result.pos.as_deref(), Some("pack desc"));
    assert_eq!(result.neg.as_deref(), Some("nested uc"));
}

#[test]
fn a1111_marked_jpeg_comment_keeps_a1111() {
    let result = extract(&jpeg_com("p\nNegative prompt: n\nSteps: 1"));
    assert_eq!(result.source, "a1111");
    assert_eq!(result.pos.as_deref(), Some("p"));
    assert_eq!(result.neg.as_deref(), Some("n"));
}
