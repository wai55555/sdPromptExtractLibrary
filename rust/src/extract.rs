//! 抽出の入口（REQ-L2・REQ-L4）。Python 実装 `src/prompt_extract/extract.py` と同じ。

use serde_json::{json, Value};

use crate::flat::{self, Candidates, A1111, COMFYUI, ERROR, INVOKEAI, NONE, NOVELAI, PRIORITY, SWARMUI, UNKNOWN};
use crate::graph::normalize;
use crate::records::Record;
use crate::resolver::{AnchorResolution, GraphResolution, Resolver};
use crate::version::SEMANTICS_VERSION;

pub const EXTRACTED: &str = "extracted";
pub const UNEXTRACTED: &str = "unextracted";

#[derive(Debug, Clone)]
pub struct ExtractionResult {
    pub source: &'static str,
    pub pos: Option<String>,
    pub neg: Option<String>,
    pub status: &'static str,
    pub provenance: Value,
    pub unconnected_texts: Vec<String>,
}

impl ExtractionResult {
    pub fn as_json(&self) -> Value {
        json!({
            "source": self.source,
            "pos": self.pos,
            "neg": self.neg,
            "status": self.status,
            "provenance": self.provenance,
            "unconnected_texts": self.unconnected_texts,
            "semantics_version": SEMANTICS_VERSION,
        })
    }
}

fn result(
    source: &'static str,
    pos: Option<String>,
    neg: Option<String>,
    provenance: Value,
    unconnected: Vec<String>,
) -> ExtractionResult {
    let extracted = pos.is_some();
    ExtractionResult {
        source,
        pos,
        neg: if extracted {
            Some(neg.unwrap_or_default())
        } else {
            None
        },
        status: if extracted { EXTRACTED } else { UNEXTRACTED },
        provenance,
        unconnected_texts: unconnected,
    }
}

fn anchor_json(anchor: &AnchorResolution) -> Value {
    json!({
        "node": anchor.node,
        "class_type": anchor.class_type,
        "pos": anchor.pos,
        "neg": anchor.neg,
    })
}

fn comfyui(candidates: &Candidates) -> Option<ExtractionResult> {
    let mut unconnected: Vec<String> = Vec::new();
    let mut anchors_detail: Vec<Value> = Vec::new();
    let mut reason: &'static str = "no_graph";
    let mut attempted: Vec<&'static str> = Vec::new();
    for (kind, body) in &candidates.comfy {
        let Some(graph) = normalize(kind, body) else {
            continue;
        };
        let mut resolver = Resolver::new(&graph);
        let resolution: GraphResolution = resolver.resolve();
        attempted.push(kind);
        let local_unconnected = resolution.unconnected.clone();
        for text in &local_unconnected {
            if !unconnected.contains(text) {
                unconnected.push(text.clone());
            }
        }
        for anchor in &resolution.anchors {
            let value = anchor_json(anchor);
            if !anchors_detail.contains(&value) {
                anchors_detail.push(value);
            }
        }
        if resolution.extracted() {
            let mut provenance = json!({"kind": format!("comfyui.{}", kind)});
            if resolution.anchors.len() > 1 {
                provenance["anchors"] = Value::Array(
                    resolution.anchors.iter().map(anchor_json).collect(),
                );
            }
            return Some(result(
                COMFYUI,
                resolution.pos,
                resolution.neg,
                provenance,
                local_unconnected,
            ));
        }
        reason = resolution.reason.unwrap_or("no_text");
    }

    // REQ-L11: グラフから1件も取れない場合に限り parameters を A1111 として解釈する。
    if candidates.detected.contains(COMFYUI) {
        if let Some(params) = candidates.a1111.first() {
            let (pos, neg) = flat::split_a1111(params);
            if !pos.is_empty() {
                return Some(result(
                    COMFYUI,
                    Some(pos),
                    Some(neg),
                    json!({"kind": "comfyui.parameters_fallback"}),
                    unconnected,
                ));
            }
        }
    }

    if candidates.comfy.is_empty() {
        if candidates.notes.iter().any(|note| note.ends_with("-not-json")) {
            let kind = if candidates.notes.contains(&"prompt-not-json") {
                "prompt"
            } else {
                "workflow"
            };
            return Some(result(
                COMFYUI,
                None,
                None,
                json!({"kind": format!("comfyui.{}", kind), "reason": "unparsable"}),
                unconnected,
            ));
        }
        return None;
    }
    let kind = attempted
        .first()
        .copied()
        .or_else(|| candidates.comfy.first().map(|(kind, _)| *kind))
        .unwrap_or("prompt");
    let mut provenance = json!({"kind": format!("comfyui.{}", kind), "reason": reason});
    if anchors_detail.len() > 1 {
        provenance["anchors"] = Value::Array(anchors_detail);
    }
    Some(result(COMFYUI, None, None, provenance, unconnected))
}

/// レコード群から pos/neg を抽出する。
pub fn extract(records: &[Record]) -> ExtractionResult {
    extract_with(records, false)
}

/// ``read_error`` が true のときは ``source='error'`` を返す。
pub fn extract_with(records: &[Record], read_error: bool) -> ExtractionResult {
    if read_error {
        return result(ERROR, None, None, json!({"kind": "error", "reason": "read_error"}), Vec::new());
    }
    if records.is_empty() {
        return result(NONE, None, None, json!({"kind": "none"}), Vec::new());
    }
    let candidates = flat::collect(records);

    if let Some((pos, neg)) = candidates.novelai.first() {
        let kind = if neg.is_empty() {
            "novelai.comment_prompt"
        } else {
            "novelai.comment_uc"
        };
        return result(
            NOVELAI,
            Some(pos.clone()),
            Some(neg.clone()),
            json!({"kind": kind}),
            Vec::new(),
        );
    }

    let comfy = comfyui(&candidates);
    if let Some(found) = &comfy {
        if found.status == EXTRACTED {
            return found.clone();
        }
    }

    if let Some(params) = candidates.a1111.first() {
        let (pos, neg) = flat::split_a1111(params);
        if !pos.is_empty() {
            return result(A1111, Some(pos), Some(neg), json!({"kind": "a1111.parameters"}), Vec::new());
        }
    }
    if let Some((pos, neg)) = candidates.swarmui.first() {
        return result(
            SWARMUI,
            Some(pos.clone()),
            Some(neg.clone()),
            json!({"kind": "swarmui.sui_image_params"}),
            Vec::new(),
        );
    }
    if let Some((pos, neg)) = candidates.invokeai.first() {
        return result(
            INVOKEAI,
            Some(pos.clone()),
            Some(neg.clone()),
            json!({"kind": "invokeai.invokeai_metadata"}),
            Vec::new(),
        );
    }
    if candidates.description.is_some() && candidates.detected.is_empty() {
        return result(
            UNKNOWN,
            candidates.description.clone(),
            Some(String::new()),
            json!({"kind": "unknown.description"}),
            Vec::new(),
        );
    }
    if let Some(found) = comfy {
        return found;
    }
    if let Some(source) = PRIORITY.iter().find(|source| candidates.detected.contains(*source)) {
        return result(source, None, None, json!({"kind": source, "reason": "no_pos"}), Vec::new());
    }
    result(UNKNOWN, None, None, json!({"kind": "unknown", "reason": "no_pos"}), Vec::new())
}

/// 仕様 §1.3 の dict 構造で返す。
pub fn extract_dict(records: &[Record]) -> Value {
    extract(records).as_json()
}
