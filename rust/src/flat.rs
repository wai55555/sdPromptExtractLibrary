//! フラット形式の抽出と候補の振り分け（REQ-L6）。仕様 §3 の規則。
//! Python 実装 `src/prompt_extract/flat.py` と同じ規則。

use std::collections::BTreeSet;

use serde_json::Value;

use crate::records::{is_exif_source, is_png_parameters_source, Record};

pub const NOVELAI: &str = "novelai";
pub const COMFYUI: &str = "comfyui";
pub const A1111: &str = "a1111";
pub const SWARMUI: &str = "swarmui";
pub const INVOKEAI: &str = "invokeai";
pub const UNKNOWN: &str = "unknown";
pub const NONE: &str = "none";
pub const ERROR: &str = "error";

pub const PRIORITY: [&str; 5] = [NOVELAI, COMFYUI, A1111, SWARMUI, INVOKEAI];

/// 本文が JSON オブジェクトなら Value、そうでなければ None。
pub fn parse_json_object(text: &str) -> Option<Value> {
    // JSON の空白（RFC 8259）だけを落とす。Unicode 空白全般は落とさない
    // （Python 実装の strip と境界をそろえる）。
    let stripped = text.trim_matches(|c| matches!(c, ' ' | '\t' | '\r' | '\n'));
    if !stripped.starts_with('{') {
        return None;
    }
    let value: Value = serde_json::from_str(stripped).ok()?;
    if value.is_object() {
        Some(value)
    } else {
        None
    }
}

fn split_lines(text: &str) -> Vec<String> {
    let mut lines: Vec<String> = text
        .split('\n')
        .map(|line| line.strip_suffix('\r').unwrap_or(line).to_string())
        .collect();
    while lines.last().map(|line| line.is_empty()).unwrap_or(false) {
        lines.pop();
    }
    lines
}

/// ``parameters`` テキストを (pos, neg) に分ける（仕様 §3）。
pub fn split_a1111(text: &str) -> (String, String) {
    let mut lines = split_lines(text);
    if lines.last().map(|line| line.starts_with("Steps:")).unwrap_or(false) {
        lines.pop();
    }
    let index = lines.iter().position(|line| line.starts_with("Negative prompt:"));
    let Some(index) = index else {
        return (lines.join("\n"), String::new());
    };
    let pos = lines[..index].join("\n");
    let mut first = lines[index]["Negative prompt:".len()..].to_string();
    if first.starts_with(' ') {
        first = first[1..].to_string();
    }
    let mut neg_lines = vec![first];
    neg_lines.extend(lines[index + 1..].iter().cloned());
    (pos, neg_lines.join("\n"))
}

/// ``parameters`` 形式テキストか（候補の振り分け用）。
pub fn looks_like_parameters(text: &str) -> bool {
    let lines = split_lines(text);
    if lines.iter().any(|line| line.starts_with("Negative prompt:")) {
        return true;
    }
    lines.last().map(|line| line.starts_with("Steps:")).unwrap_or(false)
}

/// NovelAI 設定 JSON の判定に使うキー集合（既存の判定と同じもの）。
pub const NOVELAI_SETTING_KEYS: [&str; 12] = [
    "uc",
    "sampler",
    "scale",
    "seed",
    "steps",
    "strength",
    "noise",
    "noise_schedule",
    "sm",
    "sm_dyn",
    "n_samples",
    "cfg_rescale",
];

/// NovelAI 設定 JSON の構造確認（JPEG COM 用）。
///
/// - 設定キー（[`NOVELAI_SETTING_KEYS`]）を 2 個以上持つ JSON オブジェクト、または
/// - `Comment`（文字列）と `Description` を持つパック形式。
pub fn is_novelai_settings_json(body: &str) -> bool {
    let Some(obj) = parse_json_object(body) else {
        return false;
    };
    let matched = NOVELAI_SETTING_KEYS
        .iter()
        .filter(|key| obj.get(**key).is_some())
        .count();
    if matched >= 2 {
        return true;
    }
    obj.get("Comment").map(Value::is_string).unwrap_or(false)
        && obj.get("Description").is_some()
}

/// API 形式の ComfyUI グラフ（空でなく、全値が class_type を持つオブジェクト）か。
pub fn is_comfy_api_prompt_json(value: &Value) -> bool {
    let Some(map) = value.as_object() else {
        return false;
    };
    if map.is_empty() {
        return false;
    }
    map.values().all(|node| {
        node.as_object()
            .and_then(|node| node.get("class_type"))
            .and_then(Value::as_str)
            .is_some()
    })
}

/// workflow のノードらしい要素（id と type 文字列を持つオブジェクト）か。
pub fn is_workflow_node(node: &Value) -> bool {
    node.as_object()
        .map(|obj| {
            obj.get("id").map(|id| !id.is_null()).unwrap_or(false)
                && obj.get("type").map(Value::is_string).unwrap_or(false)
        })
        .unwrap_or(false)
}

/// UI 形式の ComfyUI workflow（nodes 配列＋links 配列＋ノードらしい要素）か。
///
/// 空配列や非ノード要素だけの `nodes` は workflow とみなさない。
pub fn is_comfy_workflow_json(value: &Value) -> bool {
    let Some(obj) = value.as_object() else {
        return false;
    };
    let nodes = obj.get("nodes").and_then(Value::as_array);
    let links = obj.get("links").map(Value::is_array).unwrap_or(false);
    links && nodes.map(|nodes| nodes.iter().any(is_workflow_node)).unwrap_or(false)
}

/// workflow 本文の構造判定（bare 形式または `{"workflow": {...}}` のラッパ）。
pub fn is_workflow_json(value: &Value) -> bool {
    if is_comfy_workflow_json(value) {
        return true;
    }
    value
        .get("workflow")
        .map(is_comfy_workflow_json)
        .unwrap_or(false)
}

/// JPEG COM 本文が ComfyUI のグラフ JSON なら、その候補種別（prompt/workflow）を返す。
///
/// 汎用 JSON は該当しない。workflow はノードらしい要素が最低 1 つあることを要求する。
pub fn comfy_carrier_kinds(body: &str) -> Vec<&'static str> {
    let Some(obj) = parse_json_object(body) else {
        return Vec::new();
    };
    let mut kinds: Vec<&'static str> = Vec::new();
    if let Some(inner) = obj.get("prompt") {
        if inner.is_object() && is_comfy_api_prompt_json(inner) {
            kinds.push("prompt");
        }
    }
    if kinds.is_empty() && is_comfy_api_prompt_json(&obj) {
        kinds.push("prompt");
    }
    if is_workflow_json(&obj) {
        kinds.push("workflow");
    }
    kinds
}

/// JPEG COM の NovelAI 設定 JSON から (pos, neg) を作る。
///
/// 既存の [`novelai_pair`] を再利用する。通常は本文自身が設定 JSON
/// （`prompt`／`uc`）。パック形式（`Comment` が JSON 文字列 ＋ `Description`）では、
/// `Comment` を設定 JSON、`Description` を pos として扱う。
pub fn novelai_comment_pair(body: &str) -> Option<(String, String)> {
    let obj = parse_json_object(body)?;
    if obj.get("prompt").is_some() || obj.get("uc").is_some() {
        if let Some(pair) = novelai_pair(body, None) {
            return Some(pair);
        }
        // トップレベルの prompt が空などで pair にならない場合は、パック形式
        // （Comment が JSON 文字列＋Description）へフォールスルーする。
    }
    if let Some(Value::String(nested)) = obj.get("Comment") {
        let description = obj
            .get("Description")
            .and_then(Value::as_str)
            .filter(|text| !text.is_empty());
        return novelai_pair(nested, description);
    }
    None
}

/// NovelAI の (pos, neg)。NovelAI と判定できなければ None。
pub fn novelai_pair(comment_body: &str, description: Option<&str>) -> Option<(String, String)> {
    let obj = parse_json_object(comment_body)?;
    if obj.get("prompt").is_none() && obj.get("uc").is_none() {
        return None;
    }
    let pos = match description {
        Some(text) if !text.is_empty() => Some(text.to_string()),
        _ => obj
            .get("prompt")
            .and_then(Value::as_str)
            .filter(|text| !text.is_empty())
            .map(ToString::to_string),
    }?;
    let neg = obj
        .get("uc")
        .and_then(Value::as_str)
        .unwrap_or("")
        .to_string();
    Some((pos, neg))
}

/// SwarmUI のパラメータ本体（``sui_image_params`` を持つ JSON のみ）。
pub fn swarmui_params(body: &str) -> Option<Value> {
    let obj = parse_json_object(body)?;
    let inner = obj.get("sui_image_params")?;
    if inner.is_object() {
        Some(inner.clone())
    } else {
        None
    }
}

pub fn swarmui_pair(params: &Value) -> Option<(String, String)> {
    let pos = params
        .get("prompt")
        .and_then(Value::as_str)
        .filter(|text| !text.is_empty())?;
    let neg = params
        .get("negativeprompt")
        .and_then(Value::as_str)
        .unwrap_or("");
    Some((pos.to_string(), neg.to_string()))
}

pub fn invokeai_pair(body: &str) -> Option<(String, String)> {
    let obj = parse_json_object(body)?;
    let pos = obj
        .get("positive_prompt")
        .and_then(Value::as_str)
        .filter(|text| !text.is_empty())?;
    let neg = obj
        .get("negative_prompt")
        .and_then(Value::as_str)
        .unwrap_or("");
    Some((pos.to_string(), neg.to_string()))
}

#[derive(Debug, Default)]
pub struct Candidates {
    pub description: Option<String>,
    pub novelai: Vec<(String, String)>,
    pub comfy: Vec<(&'static str, String)>,
    pub a1111: Vec<String>,
    pub swarmui: Vec<(String, String)>,
    pub invokeai: Vec<(String, String)>,
    pub detected: BTreeSet<&'static str>,
    pub notes: Vec<&'static str>,
}

fn dedupe<T: PartialEq + Clone>(items: Vec<T>) -> Vec<T> {
    let mut out: Vec<T> = Vec::new();
    for item in items {
        if !out.contains(&item) {
            out.push(item);
        }
    }
    out
}

fn route_parameters(body: &str, cand: &mut Candidates) {
    if let Some(params) = swarmui_params(body) {
        cand.detected.insert(SWARMUI);
        if let Some(pair) = swarmui_pair(&params) {
            cand.swarmui.push(pair);
        }
        return;
    }
    if parse_json_object(body).is_some() {
        cand.notes.push("parameters-json-unknown");
        return;
    }
    if looks_like_parameters(body) {
        cand.a1111.push(body.to_string());
    }
}

/// レコード群を候補へ振り分ける（仕様 §3 の規則）。
pub fn collect(records: &[Record]) -> Candidates {
    let mut cand = Candidates::default();
    for record in records {
        if record.is_xmp() {
            continue;
        }
        if record.keyword.as_deref() == Some("Description")
            && record.source == "PngText"
            && cand.description.is_none()
            && !record.body.is_empty()
        {
            cand.description = Some(record.body.clone());
        }
    }
    for record in records {
        if record.is_xmp() {
            continue;
        }
        let keyword = record.keyword.as_deref();
        let source = record.source.as_str();
        let body = record.body.as_str();
        match keyword {
            Some("Comment") if source == "PngText" => {
                if let Some(obj) = parse_json_object(body) {
                    if obj.get("prompt").is_some() || obj.get("uc").is_some() {
                        cand.detected.insert(NOVELAI);
                        if let Some(pair) = novelai_pair(body, cand.description.as_deref()) {
                            cand.novelai.push(pair);
                        }
                    }
                }
            }
            Some("invokeai_metadata") => {
                cand.detected.insert(INVOKEAI);
                if let Some(pair) = invokeai_pair(body) {
                    cand.invokeai.push(pair);
                }
            }
            Some("parameters") if is_png_parameters_source(source) => {
                route_parameters(body, &mut cand);
            }
            Some("UserComment") if is_exif_source(source) => {
                if parse_json_object(body).is_some() {
                    cand.detected.insert(COMFYUI);
                    cand.comfy.push(("prompt", body.to_string()));
                    if let Some(params) = swarmui_params(body) {
                        cand.detected.insert(SWARMUI);
                        if let Some(pair) = swarmui_pair(&params) {
                            cand.swarmui.push(pair);
                        }
                    }
                } else if looks_like_parameters(body) {
                    cand.a1111.push(body.to_string());
                }
            }
            Some("ImageDescription") if is_exif_source(source) => {
                if looks_like_parameters(body) {
                    cand.a1111.push(body.to_string());
                }
            }
            Some("Model") if is_exif_source(source) => {
                if let Some(params) = swarmui_params(body) {
                    cand.detected.insert(SWARMUI);
                    if let Some(pair) = swarmui_pair(&params) {
                        cand.swarmui.push(pair);
                    }
                }
            }
            _ => {
                if source == "JpegComment" {
                    // 同じ本文から該当する候補をすべて集める（上位候補の pair が
                    // 不成立でも下位候補を落とさない。優先順位は extract 側で決まる）。
                    if is_novelai_settings_json(body) {
                        cand.detected.insert(NOVELAI);
                        if let Some(pair) = novelai_comment_pair(body) {
                            cand.novelai.push(pair);
                        }
                    }
                    let comfy_kinds = comfy_carrier_kinds(body);
                    if !comfy_kinds.is_empty() {
                        cand.detected.insert(COMFYUI);
                        for kind in comfy_kinds {
                            cand.comfy.push((kind, body.to_string()));
                        }
                    }
                    if let Some(params) = swarmui_params(body) {
                        cand.detected.insert(SWARMUI);
                        if let Some(pair) = swarmui_pair(&params) {
                            cand.swarmui.push(pair);
                        }
                    }
                    if looks_like_parameters(body) {
                        cand.a1111.push(body.to_string());
                    }
                }
            }
        }
    }
    // `prompt` キー（ComfyUI API 形式）と `workflow` を最後にまとめて拾う。
    for record in records {
        if record.is_xmp() {
            continue;
        }
        let source = record.source.as_str();
        if !is_png_parameters_source(source) {
            continue;
        }
        match record.keyword.as_deref() {
            Some("prompt") => {
                cand.detected.insert(COMFYUI);
                if parse_json_object(&record.body).is_some() {
                    cand.comfy.push(("prompt", record.body.clone()));
                } else {
                    cand.notes.push("prompt-not-json");
                }
            }
            Some("workflow") => {
                match parse_json_object(&record.body) {
                    None => {
                        cand.detected.insert(COMFYUI);
                        cand.notes.push("workflow-not-json");
                    }
                    Some(obj) => {
                        if is_workflow_json(&obj) {
                            cand.detected.insert(COMFYUI);
                            cand.comfy.push(("workflow", record.body.clone()));
                        }
                        // 空配列・非ノード要素だけの JSON は workflow とみなさない
                        // （生成元の判定にも使わない）。
                    }
                }
            }
            _ => {}
        }
    }
    cand.a1111 = dedupe(cand.a1111);
    // API 形式（prompt）を UI 形式（workflow）より先に。同じ形式内はレコード順。
    let prompts: Vec<(&'static str, String)> = cand
        .comfy
        .iter()
        .filter(|(kind, _)| *kind == "prompt")
        .cloned()
        .collect();
    let workflows: Vec<(&'static str, String)> = cand
        .comfy
        .iter()
        .filter(|(kind, _)| *kind != "prompt")
        .cloned()
        .collect();
    cand.comfy = dedupe(prompts.into_iter().chain(workflows).collect());
    cand
}
