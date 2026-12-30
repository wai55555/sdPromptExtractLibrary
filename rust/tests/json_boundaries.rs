//! JSON 境界とパック形式の回帰テスト（公開 API 経由）。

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

#[test]
fn cyclic_delimiter_links_do_not_raise() {
    let graph = r#"{
        "1": {"class_type": "StringConcatenate", "inputs": {"string_a": "a", "string_b": "b", "delimiter": ["2", 0]}},
        "2": {"class_type": "StringConcatenate", "inputs": {"string_a": "c", "string_b": "d", "delimiter": ["1", 0]}}
    }"#;
    let result = extract(&[Record::new("PngText", graph, Some("prompt"))]);
    assert_eq!(result.status, "unextracted");
    assert!(result.pos.is_none());
}

#[test]
fn cyclic_delimiter_on_anchor_path_is_unextracted() {
    let graph = r#"{
        "1": {"class_type": "StringConcatenate", "inputs": {"string_a": "a", "string_b": "b", "delimiter": ["2", 0]}},
        "2": {"class_type": "StringConcatenate", "inputs": {"string_a": "c", "string_b": "d", "delimiter": ["1", 0]}},
        "3": {"class_type": "CLIPTextEncode", "inputs": {"text": ["1", 0]}},
        "4": {"class_type": "CLIPTextEncode", "inputs": {"text": "neg"}},
        "5": {"class_type": "KSampler", "inputs": {"positive": ["3", 0], "negative": ["4", 0]}}
    }"#;
    let result = extract(&[Record::new("PngText", graph, Some("prompt"))]);
    assert_eq!(result.status, "unextracted");
    assert!(result.pos.is_none());
}

#[test]
fn unresolved_delimiter_link_makes_concat_unresolved() {
    let graph = r#"{
        "1": {"class_type": "StringConcatenate", "inputs": {"string_a": "a", "string_b": "b", "delimiter": ["9", 0]}},
        "9": {"class_type": "Mystery Loader", "inputs": {}},
        "3": {"class_type": "CLIPTextEncode", "inputs": {"text": ["1", 0]}},
        "5": {"class_type": "KSampler", "inputs": {"positive": ["3", 0]}}
    }"#;
    let result = extract(&[Record::new("PngText", graph, Some("prompt"))]);
    assert_eq!(result.status, "unextracted");
}

fn deep_body(depth: usize) -> String {
    let mut body = String::from(r#"{"prompt":"p","uc":"n","steps":1,"x":"#);
    body.push_str(&"[".repeat(depth));
    body.push_str(&"]".repeat(depth));
    body.push('}');
    body
}

#[test]
fn json_depth_boundary_matches_serde() {
    let accepted = extract(&jpeg_com(&deep_body(126)));
    assert_eq!((accepted.source, accepted.status), ("novelai", "extracted"));
    let rejected = extract(&jpeg_com(&deep_body(127)));
    assert_eq!((rejected.source, rejected.status), ("unknown", "unextracted"));
}

#[test]
fn integer_range_boundary_matches_serde() {
    let huge = format!("{{\"prompt\":\"p\",\"uc\":\"n\",\"steps\":1,\"seed\":1{}}}", "0".repeat(400));
    let r1 = extract(&jpeg_com(&huge));
    assert_eq!((r1.source, r1.status), ("unknown", "unextracted"));
    let ok = r#"{"prompt":"p","uc":"n","steps":1,"seed":10000000000000000000000}"#;
    let r2 = extract(&jpeg_com(ok));
    assert_eq!((r2.source, r2.pos.as_deref()), ("novelai", Some("p")));
}

#[test]
fn unicode_whitespace_prefix_and_trailing_are_rejected() {
    let body = r#"{"prompt":"p","uc":"n","steps":1,"seed":2}"#;
    for text in [
        format!("\u{00a0}{body}"),
        format!("\u{3000}{body}"),
        format!("{body}\u{00a0}"),
        format!("{body}\u{3000}"),
        format!("{body}\u{000b}"),
    ] {
        let result = extract(&jpeg_com(&text));
        assert_eq!(result.source, "unknown");
        assert!(result.pos.is_none());
    }
    let ok = extract(&jpeg_com(&format!("{body} ")));
    assert_eq!((ok.source, ok.pos.as_deref()), ("novelai", Some("p")));
}

#[test]
fn unicode_whitespace_prefix_on_prompt_path_is_unextracted() {
    let body = format!("\u{00a0}{}", r#"{"1":{"class_type":"KSampler","inputs":{}}}"#);
    let result = extract(&[Record::new("PngText", body, Some("prompt"))]);
    assert_eq!(result.source, "comfyui");
    assert_eq!(result.status, "unextracted");
}

#[test]
fn explicit_empty_delimiter_is_used() {
    let base = |delimiter: &str| {
        format!(
            r#"{{
                "1": {{"class_type": "StringConstant", "inputs": {{"string": ""}}}},
                "2": {{"class_type": "StringConstant", "inputs": {{"string": "a"}}}},
                "3": {{"class_type": "StringConstant", "inputs": {{"string": "b"}}}},
                "4": {{"class_type": "JoinStrings", "inputs": {{"string1": ["2", 0], "string2": ["3", 0], "delimiter": {delimiter}}}}},
                "5": {{"class_type": "CLIPTextEncode", "inputs": {{"text": ["4", 0]}}}},
                "7": {{"class_type": "KSampler", "inputs": {{"positive": ["5", 0]}}}}
            }}"#
        )
    };
    for delimiter in [r#"["1", 0]"#, r#""""#] {
        let result = extract(&[Record::new("PngText", base(delimiter), Some("prompt"))]);
        assert_eq!(result.pos.as_deref(), Some("ab"), "{delimiter}");
    }
}

#[test]
fn deep_encoder_ports_chain_hits_depth_limit() {
    let count = 70usize;
    let mut graph = String::from("{");
    for i in 0..count {
        if i > 0 { graph.push(','); }
        let positive = if i == count - 1 {
            "\"base text\"".to_string()
        } else {
            format!("[\"{}\", 1]", i + 1)
        };
        graph.push_str(&format!(
            r#""{i}": {{"class_type": "Efficient Loader", "inputs": {{"positive": {positive}}}}}"#
        ));
    }
    graph.push_str(r#","s": {"class_type": "KSampler", "inputs": {"positive": ["0", 1], "negative": ["1", 2]}}}"#);
    let result = extract(&[Record::new("PngText", graph, Some("prompt"))]);
    assert_eq!(result.status, "unextracted");
}

#[test]
fn shared_dag_is_memoized() {
    let depth = 30usize;
    let mut graph = String::from(r#"{"0": {"class_type": "Mystery", "inputs": {}}"#);
    for i in 1..=depth {
        graph.push_str(&format!(
            r#","{i}": {{"class_type": "StringConcatenate", "inputs": {{"string_a": ["{p}", 0], "string_b": ["{p}", 0], "delimiter": ","}}}}"#,
            p = i - 1
        ));
    }
    graph.push_str(&format!(
        r#","a": {{"class_type": "CLIPTextEncode", "inputs": {{"text": ["{depth}", 0]}}}},
           "c": {{"class_type": "KSampler", "inputs": {{"positive": ["a", 0]}}}}}}"#
    ));
    let started = std::time::Instant::now();
    let result = extract(&[Record::new("PngText", graph, Some("prompt"))]);
    assert!(started.elapsed().as_secs_f64() < 2.0);
    assert_eq!(result.status, "unextracted");
}

#[test]
fn memoized_dag_keeps_semantics() {
    let graph = r#"{
        "0": {"class_type": "PrimitiveString", "inputs": {"value": "x"}},
        "1": {"class_type": "StringConcatenate", "inputs": {"string_a": ["0", 0], "string_b": ["0", 0], "delimiter": "|"}},
        "2": {"class_type": "StringConcatenate", "inputs": {"string_a": ["1", 0], "string_b": ["1", 0], "delimiter": "|"}},
        "3": {"class_type": "StringConcatenate", "inputs": {"string_a": ["2", 0], "string_b": ["2", 0], "delimiter": "|"}},
        "a": {"class_type": "CLIPTextEncode", "inputs": {"text": ["3", 0]}},
        "c": {"class_type": "KSampler", "inputs": {"positive": ["a", 0]}}
    }"#;
    let result = extract(&[Record::new("PngText", graph, Some("prompt"))]);
    let mut expected = String::from("x");
    for _ in 0..3 {
        expected = format!("{expected}|{expected}");
    }
    assert_eq!(result.pos.as_deref(), Some(expected.as_str()));
}


#[test]
fn graph_trailing_non_json_whitespace_is_rejected() {
    let body = r#"{"1":{"class_type":"KSampler","inputs":{"positive":["2",0]}},"2":{"class_type":"CLIPTextEncode","inputs":{"text":"pos"}}}"#;
    for suffix in ["\u{00a0}", "\u{3000}", "\u{001c}"] {
        let text = format!("{body}{suffix}");
        let result = extract(&[Record::new("PngText", text, Some("prompt"))]);
        assert_eq!(result.source, "comfyui", "{suffix}");
        assert_eq!(result.status, "unextracted", "{suffix}");
        assert_eq!(result.provenance["reason"], "unparsable", "{suffix}");
    }
    let ok = extract(&[Record::new("PngText", format!("{body} "), Some("prompt"))]);
    assert_eq!(ok.pos.as_deref(), Some("pos"));
}

#[test]
fn workflow_non_json_reports_workflow_kind() {
    let result = extract(&[Record::new("PngText", "not json", Some("workflow"))]);
    assert_eq!(result.source, "comfyui");
    assert_eq!(result.provenance["kind"], "comfyui.workflow");
    assert_eq!(result.provenance["reason"], "unparsable");
}

#[test]
fn workflow_non_graph_json_does_not_block_description() {
    for body in [
        r#"{"foo": 1}"#,
        r#"{"nodes": [], "links": []}"#,
        r#"{"nodes": [1, "x"], "links": []}"#,
        r#"{"nodes": [{"id": 1}], "links": []}"#,
        r#"{"nodes": [{"type": "KSampler"}], "links": []}"#,
    ] {
        let records = vec![
            Record::new("PngText", body, Some("workflow")),
            Record::new("PngText", "synthetic description", Some("Description")),
        ];
        let result = extract(&records);
        assert_eq!(result.source, "unknown", "{body}");
        assert_eq!(result.pos.as_deref(), Some("synthetic description"), "{body}");
        assert_eq!(result.provenance["kind"], "unknown.description");
    }
}

#[test]
fn workflow_with_node_like_element_is_candidate() {
    let body = r#"{"nodes": [{"id": 1, "type": "KSampler"}], "links": []}"#;
    let records = vec![
        Record::new("PngText", body, Some("workflow")),
        Record::new("PngText", "synthetic description", Some("Description")),
    ];
    let result = extract(&records);
    assert_eq!(result.source, "comfyui");
    assert_eq!(result.status, "unextracted");
    assert_eq!(result.provenance["kind"], "comfyui.workflow");
    assert!(result.pos.is_none());
}

#[test]
fn jps_empty_delimiter_and_missing_delimiter_default() {
    let jps = r#"{
        "2": {"class_type": "StringConstant", "inputs": {"string": "a"}},
        "3": {"class_type": "StringConstant", "inputs": {"string": "b"}},
        "4": {"class_type": "Text Concatenate (JPS)", "inputs": {"text1": ["2", 0], "text2": ["3", 0], "delimiter": ""}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"text": ["4", 0]}},
        "7": {"class_type": "KSampler", "inputs": {"positive": ["5", 0]}}
    }"#;
    assert_eq!(extract(&[Record::new("PngText", jps, Some("prompt"))]).pos.as_deref(), Some("ab"));
    let missing = r#"{
        "2": {"class_type": "StringConstant", "inputs": {"string": "a"}},
        "3": {"class_type": "StringConstant", "inputs": {"string": "b"}},
        "4": {"class_type": "JoinStrings", "inputs": {"string1": ["2", 0], "string2": ["3", 0]}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"text": ["4", 0]}},
        "7": {"class_type": "KSampler", "inputs": {"positive": ["5", 0]}}
    }"#;
    assert_eq!(extract(&[Record::new("PngText", missing, Some("prompt"))]).pos.as_deref(), Some("a b"));
}

fn encoder_ports_chain(count: usize) -> String {
    let mut graph = String::from("{");
    for i in 0..count {
        if i > 0 {
            graph.push(',');
        }
        let positive = if i == count - 1 {
            "\"base text\"".to_string()
        } else {
            format!("[\"{}\", 1]", i + 1)
        };
        graph.push_str(&format!(
            r#""{i}": {{"class_type": "Efficient Loader", "inputs": {{"positive": {positive}}}}}"#
        ));
    }
    graph.push_str(r#","s": {"class_type": "KSampler", "inputs": {"positive": ["0", 1]}}}"#);
    graph
}

#[test]
fn encoder_ports_depth_boundary_65_66() {
    let ok = extract(&[Record::new("PngText", encoder_ports_chain(65), Some("prompt"))]);
    assert_eq!((ok.status, ok.pos.as_deref()), ("extracted", Some("base text")));
    let over = extract(&[Record::new("PngText", encoder_ports_chain(66), Some("prompt"))]);
    assert_eq!(over.status, "unextracted");
}

#[test]
fn deep_diamond_beyond_depth_limit_is_fast() {
    let depth = 70usize;
    let mut graph = String::from(r#"{"0": {"class_type": "Mystery", "inputs": {}}"#);
    for i in 1..=depth {
        graph.push_str(&format!(
            r#","{i}": {{"class_type": "StringConcatenate", "inputs": {{"string_a": ["{p}", 0], "string_b": ["{p}", 0], "delimiter": ","}}}}"#,
            p = i - 1
        ));
    }
    graph.push_str(&format!(
        r#","a": {{"class_type": "CLIPTextEncode", "inputs": {{"text": ["{depth}", 0]}}}},
           "c": {{"class_type": "KSampler", "inputs": {{"positive": ["a", 0]}}}}}}"#
    ));
    let started = std::time::Instant::now();
    let result = extract(&[Record::new("PngText", graph, Some("prompt"))]);
    assert!(started.elapsed().as_secs_f64() < 2.0);
    assert_eq!(result.status, "unextracted");
}
