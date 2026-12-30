//! グラフの正規化（REQ-L7）。``prompt``（API 形式）と ``workflow``（UI 形式）を
//! 共通の表現へ落とす。Python 実装（`src/prompt_extract/graph.py`）と同じ規則。

use std::collections::BTreeMap;

use serde_json::Value;

use crate::table;

#[derive(Debug, Clone, PartialEq)]
pub enum Input {
    Link(String, usize),
    Lit(Value),
}

#[derive(Debug, Clone)]
pub struct Node {
    pub class_type: String,
    pub inputs: BTreeMap<String, Input>,
}

#[derive(Debug, Clone)]
pub struct Graph {
    pub fmt: &'static str,
    pub nodes: BTreeMap<String, Node>,
    pub order: Vec<String>,
}

impl Graph {
    pub fn node(&self, id: &str) -> Option<&Node> {
        self.nodes.get(id)
    }
}

fn link_of(value: &Value) -> Option<(String, usize)> {
    let array = value.as_array()?;
    if array.len() != 2 {
        return None;
    }
    let node = array[0].as_str()?;
    let slot = array[1].as_u64()?;
    Some((node.to_string(), slot as usize))
}

fn from_api(obj: &Value) -> Option<Graph> {
    let source = match obj.get("prompt") {
        Some(inner) if inner.is_object() => inner,
        _ => obj,
    };
    let map = source.as_object()?;
    let mut nodes = BTreeMap::new();
    let mut order = Vec::new();
    for (node_id, node) in map {
        let Some(node_obj) = node.as_object() else { continue };
        let Some(class_type) = node_obj.get("class_type").and_then(Value::as_str) else {
            continue;
        };
        let mut inputs = BTreeMap::new();
        if let Some(inputs_obj) = node_obj.get("inputs").and_then(Value::as_object) {
            for (name, value) in inputs_obj {
                let input = match link_of(value) {
                    Some((target, slot)) => Input::Link(target, slot),
                    None => Input::Lit(value.clone()),
                };
                inputs.insert(name.clone(), input);
            }
        }
        nodes.insert(
            node_id.clone(),
            Node {
                class_type: class_type.to_string(),
                inputs,
            },
        );
        order.push(node_id.clone());
    }
    if nodes.is_empty() {
        return None;
    }
    Some(Graph {
        fmt: "prompt",
        nodes,
        order,
    })
}

fn ui_links(raw: Option<&Value>) -> BTreeMap<u64, (String, usize)> {
    let mut links = BTreeMap::new();
    let Some(entries) = raw.and_then(Value::as_array) else {
        return links;
    };
    for entry in entries {
        if let Some(array) = entry.as_array() {
            if array.len() >= 5 {
                let Some(link_id) = array[0].as_u64() else { continue };
                let Some(origin) = array[1].as_u64() else { continue };
                let Some(slot) = array[2].as_u64() else { continue };
                links.insert(link_id, (origin.to_string(), slot as usize));
            }
        } else if let Some(obj) = entry.as_object() {
            let link_id = obj.get("id").and_then(Value::as_u64);
            let origin = obj.get("origin_id").and_then(Value::as_u64);
            let slot = obj.get("origin_slot").and_then(Value::as_u64);
            if let (Some(link_id), Some(origin), Some(slot)) = (link_id, origin, slot) {
                links.insert(link_id, (origin.to_string(), slot as usize));
            }
        }
    }
    links
}

fn widget_values(node: &serde_json::Map<String, Value>, spec: Option<&table::Row>) -> BTreeMap<String, Input> {
    let mut out = BTreeMap::new();
    let Some(spec) = spec else { return out };
    if spec.widgets.is_empty() {
        return out;
    }
    let Some(values) = node.get("widgets_values") else {
        return out;
    };
    if let Some(obj) = values.as_object() {
        for name in spec.widgets {
            if let Some(value) = obj.get(*name) {
                out.insert((*name).to_string(), Input::Lit(value.clone()));
            }
        }
        return out;
    }
    if let Some(array) = values.as_array() {
        // 位置対応は「宣言したウィジェット数と保存された値の数が一致する」ときだけ。
        if array.len() != spec.widgets.len() {
            return out;
        }
        for (name, value) in spec.widgets.iter().zip(array.iter()) {
            out.insert((*name).to_string(), Input::Lit(value.clone()));
        }
    }
    out
}

fn from_ui(obj: &Value) -> Option<Graph> {
    let Some(raw_nodes) = obj.get("nodes").and_then(Value::as_array) else {
        if let Some(inner) = obj.get("workflow") {
            if inner.is_object() {
                return from_ui(inner);
            }
        }
        return None;
    };
    let links = ui_links(obj.get("links"));
    let mut nodes = BTreeMap::new();
    let mut order = Vec::new();
    for node in raw_nodes {
        let Some(node_obj) = node.as_object() else { continue };
        let Some(node_id) = node_obj.get("id") else { continue };
        let Some(class_type) = node_obj.get("type").and_then(Value::as_str) else {
            continue;
        };
        let id = match node_id {
            Value::Number(number) => number.to_string(),
            Value::String(text) => text.clone(),
            _ => continue,
        };
        let spec = table::spec(class_type);
        let mut inputs = widget_values(node_obj, spec);
        if let Some(entries) = node_obj.get("inputs").and_then(Value::as_array) {
            for entry in entries {
                let Some(entry_obj) = entry.as_object() else { continue };
                let Some(name) = entry_obj.get("name").and_then(Value::as_str) else {
                    continue;
                };
                let Some(link_id) = entry_obj.get("link").and_then(Value::as_u64) else {
                    continue;
                };
                if let Some((origin, slot)) = links.get(&link_id) {
                    inputs.insert(name.to_string(), Input::Link(origin.clone(), *slot));
                }
            }
        }
        nodes.insert(
            id.clone(),
            Node {
                class_type: class_type.to_string(),
                inputs,
            },
        );
        order.push(id);
    }
    if nodes.is_empty() {
        return None;
    }
    Some(Graph {
        fmt: "workflow",
        nodes,
        order,
    })
}

/// ``prompt`` / ``workflow`` の生テキストを正規化する。解析できなければ None。
pub fn normalize(kind: &str, body: &str) -> Option<Graph> {
    // JSON の空白（RFC 8259）だけを落とす（Python 実装と境界をそろえる）。
    let text = body.trim_matches(|c| matches!(c, ' ' | '\t' | '\r' | '\n'));
    if !text.starts_with('{') {
        return None;
    }
    let obj: Value = serde_json::from_str(text).ok()?;
    if !obj.is_object() {
        return None;
    }
    if kind == "workflow" {
        if let Some(graph) = from_ui(&obj) {
            return Some(graph);
        }
        if let Some(graph) = from_api(&obj) {
            return Some(graph);
        }
        return from_ui(&obj);
    }
    if let Some(graph) = from_api(&obj) {
        return Some(graph);
    }
    from_ui(&obj)
}

/// ノード id の決定的な並び順（数値は数値として、他は文字列として）。
pub fn node_id_key(id: &str) -> (u8, i64, String) {
    match id.parse::<i64>() {
        Ok(value) => (0, value, String::new()),
        Err(_) => (1, 0, id.to_string()),
    }
}
