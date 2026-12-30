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

#[test]
fn comfyui_prompt_json_in_jpeg_comment_is_extracted() {
    let body = r#"{
        "1": {"class_type": "KSampler", "inputs": {"positive": ["2", 0], "negative": ["3", 0]}},
        "2": {"class_type": "CLIPTextEncode", "inputs": {"text": "synthetic comfy pos"}},
        "3": {"class_type": "CLIPTextEncode", "inputs": {"text": "synthetic comfy neg"}}
    }"#;
    let result = extract(&jpeg_com(body));
    assert_eq!(result.source, "comfyui");
    assert_eq!(result.pos.as_deref(), Some("synthetic comfy pos"));
    assert_eq!(result.neg.as_deref(), Some("synthetic comfy neg"));
    assert_eq!(result.provenance["kind"], "comfyui.prompt");
}

#[test]
fn comfyui_workflow_json_in_jpeg_comment_is_extracted() {
    let body = r#"{
        "nodes": [
            {"id": 1, "type": "CLIPTextEncode", "widgets_values": ["synthetic pos"], "inputs": []},
            {"id": 2, "type": "CLIPTextEncode", "widgets_values": ["synthetic neg"], "inputs": []},
            {"id": 3, "type": "KSampler", "widgets_values": [1, 20, 7.0, "euler", "normal", 1.0],
             "inputs": [{"name": "positive", "link": 1}, {"name": "negative", "link": 2}]}
        ],
        "links": [[1, 1, 0, 3, 1, "CONDITIONING"], [2, 2, 0, 3, 2, "CONDITIONING"]]
    }"#;
    let result = extract(&jpeg_com(body));
    assert_eq!(result.source, "comfyui");
    assert_eq!(result.pos.as_deref(), Some("synthetic pos"));
    assert_eq!(result.neg.as_deref(), Some("synthetic neg"));
    assert_eq!(result.provenance["kind"], "comfyui.workflow");
}

#[test]
fn swarmui_json_in_jpeg_comment_is_extracted() {
    let body = r#"{"sui_image_params": {"prompt": "synthetic sw pos", "negativeprompt": "synthetic sw neg"}}"#;
    let result = extract(&jpeg_com(body));
    assert_eq!(result.source, "swarmui");
    assert_eq!(result.pos.as_deref(), Some("synthetic sw pos"));
    assert_eq!(result.neg.as_deref(), Some("synthetic sw neg"));
}

#[test]
fn generic_json_in_jpeg_comment_is_not_detected() {
    for body in [
        r#"{"foo": "bar", "n": 1}"#,
        r#"{"prompt": "text not a graph"}"#,
        "{not json",
    ] {
        let result = extract(&jpeg_com(body));
        assert_eq!(result.source, "unknown", "{body}");
        assert_eq!(result.status, "unextracted", "{body}");
    }
}


#[test]
fn novelai_settings_without_pair_falls_through_to_swarmui() {
    let body = r#"{"uc": "", "steps": 20, "sui_image_params": {"prompt": "synthetic sw pos", "negativeprompt": "synthetic sw neg"}}"#;
    let result = extract(&jpeg_com(body));
    assert_eq!(result.source, "swarmui");
    assert_eq!(result.pos.as_deref(), Some("synthetic sw pos"));
    assert_eq!(result.neg.as_deref(), Some("synthetic sw neg"));
}

#[test]
fn comfyui_candidate_failure_falls_through_to_swarmui() {
    let body = r#"{"prompt": {"1": {"class_type": "Mystery", "inputs": {}}}, "sui_image_params": {"prompt": "synthetic sw pos", "negativeprompt": "synthetic sw neg"}}"#;
    let result = extract(&jpeg_com(body));
    assert_eq!(result.source, "swarmui");
    assert_eq!(result.pos.as_deref(), Some("synthetic sw pos"));
}

#[test]
fn empty_workflow_json_in_jpeg_comment_does_not_block_description() {
    for nodes in [r#"[]"#, r#"[1, "x"]"#, r#"[{"id": 1}]"#] {
        let body = format!(r#"{{"nodes": {nodes}, "links": []}}"#);
        let records = vec![
            Record::new("JpegComment", body, None),
            Record::new("PngText", "synthetic description", Some("Description")),
        ];
        let result = extract(&records);
        assert_eq!(result.source, "unknown", "{nodes}");
        assert_eq!(result.pos.as_deref(), Some("synthetic description"), "{nodes}");
        assert_eq!(result.provenance["kind"], "unknown.description");
    }
}
