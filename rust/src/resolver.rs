//! テーブル駆動のテキスト解決器（REQ-L8〜REQ-L11）。Python 実装
//! `src/prompt_extract/resolver.py` と同じ規則。

use std::collections::{BTreeSet, HashMap};

use crate::graph::{node_id_key, Graph, Input};
use crate::table::{self, Kind};

const MAX_DEPTH: usize = 64;

const NAMED_DELIMITERS: &[(&str, &str)] = &[
    ("none", ""),
    ("space", " "),
    ("comma", ", "),
    ("newline", "\n"),
    ("new line", "\n"),
];

#[derive(Debug, Clone)]
pub struct AnchorResolution {
    pub node: String,
    pub class_type: String,
    pub pos: Option<String>,
    pub neg: Option<String>,
}

#[derive(Debug, Clone, Default)]
pub struct GraphResolution {
    pub pos: Option<String>,
    pub neg: Option<String>,
    pub anchors: Vec<AnchorResolution>,
    pub unconnected: Vec<String>,
    pub reason: Option<&'static str>,
}

impl GraphResolution {
    pub fn extracted(&self) -> bool {
        self.pos.is_some()
    }
}

#[derive(Debug, Clone)]
struct MemoEntry {
    text: Option<String>,
    consumed: Vec<String>,
}

pub struct Resolver<'a> {
    graph: &'a Graph,
    used: BTreeSet<String>,
    // 共有 DAG の再評価を避けるメモ（結果, 消費したノード）。
    // 深さ上限で切り捨てた結果は残り深さ（予算）ごとに別の値になるため、
    // キーに残り深さを含める（上限到達後もメモが効くようにする）。
    text_memo: HashMap<(String, usize, usize), MemoEntry>,
    cond_memo: HashMap<(String, usize, String, usize), MemoEntry>,
    #[cfg(test)]
    text_evaluations: usize,
    #[cfg(test)]
    conditioning_evaluations: usize,
}

impl<'a> Resolver<'a> {
    pub fn new(graph: &'a Graph) -> Self {
        Self {
            graph,
            used: BTreeSet::new(),
            text_memo: HashMap::new(),
            cond_memo: HashMap::new(),
            #[cfg(test)]
            text_evaluations: 0,
            #[cfg(test)]
            conditioning_evaluations: 0,
        }
    }

    pub fn resolve(&mut self) -> GraphResolution {
        let anchors: Vec<String> = self
            .graph
            .order
            .iter()
            .filter(|id| {
                table::spec(&self.graph.nodes[*id].class_type)
                    .map(|spec| spec.kind == Kind::Anchor)
                    .unwrap_or(false)
            })
            .cloned()
            .collect();
        let mut result = GraphResolution::default();
        if anchors.is_empty() {
            result.reason = Some("no_anchor");
            result.unconnected = self.unconnected();
            return result;
        }
        for id in &anchors {
            let node = &self.graph.nodes[id];
            let spec = table::spec(&node.class_type).unwrap();
            let pos = self.direction(id, spec, "positive");
            let neg = self.direction(id, spec, "negative");
            result.anchors.push(AnchorResolution {
                node: id.clone(),
                class_type: node.class_type.clone(),
                pos,
                neg,
            });
        }
        let mut pairs: Vec<(Option<String>, String)> = result
            .anchors
            .iter()
            .map(|anchor| (anchor.pos.clone(), anchor.neg.clone().unwrap_or_default()))
            .collect();
        pairs.sort();
        pairs.dedup();
        if pairs.len() == 1 && result.anchors[0].pos.is_some() {
            result.pos = result.anchors[0].pos.clone();
            result.neg = result.anchors[0].neg.clone();
        } else if pairs.len() > 1 {
            result.reason = Some("anchor_mismatch");
        } else {
            result.reason = Some("no_text");
        }
        result.unconnected = self.unconnected();
        result
    }

    fn direction(&mut self, id: &str, spec: &table::Row, role: &str) -> Option<String> {
        // 役割が決まらなかった方向は、その試行で「消費」した印を巻き戻す。
        let before = self.used.clone();
        let text = self.direction_impl(id, spec, role);
        if text.is_none() {
            self.used = before;
        }
        text
    }

    fn direction_impl(&mut self, id: &str, spec: &table::Row, role: &str) -> Option<String> {
        let node = self.graph.node(id)?;
        if let Some(guider_key) = spec.guider {
            let link = node.inputs.get(guider_key)?;
            return self.via_guider(link, role);
        }
        let key = if role == "positive" {
            spec.positive?
        } else {
            spec.negative?
        };
        let link = node.inputs.get(key)?;
        self.conditioning(link, role, 0)
    }

    fn via_guider(&mut self, link: &Input, role: &str) -> Option<String> {
        let Input::Link(node_id, _) = link else {
            return None;
        };
        let node = self.graph.node(node_id)?;
        let spec = table::spec(&node.class_type)?;
        if spec.kind != Kind::Guider {
            return None;
        }
        let key = if role == "positive" {
            spec.positive?
        } else {
            spec.negative?
        };
        let next = node.inputs.get(key)?;
        self.conditioning(next, role, 0)
    }

    fn conditioning(&mut self, link: &Input, role: &str, depth: usize) -> Option<String> {
        if depth > MAX_DEPTH {
            return None;
        }
        let Input::Link(node_id, slot) = link else {
            return None;
        };
        let key = (node_id.clone(), *slot, role.to_string(), MAX_DEPTH - depth);
        if let Some(entry) = self.cond_memo.get(&key) {
            let text = entry.text.clone();
            let consumed = entry.consumed.clone();
            for id in consumed {
                self.used.insert(id);
            }
            return text;
        }
        let used_before = self.used.clone();
        let result = self.conditioning_inner(link, role, depth);
        let consumed: Vec<String> = self.used.difference(&used_before).cloned().collect();
        self.cond_memo.insert(
            key,
            MemoEntry {
                text: result.clone(),
                consumed,
            },
        );
        result
    }

    fn conditioning_inner(&mut self, link: &Input, role: &str, depth: usize) -> Option<String> {
        #[cfg(test)]
        {
            self.conditioning_evaluations += 1;
        }
        let Input::Link(node_id, slot) = link else {
            return None;
        };
        let node = self.graph.node(node_id)?;
        let spec = table::spec(&node.class_type)?;
        let slot = *slot;

        // 出力スロットに役割があるノード（中継兼アンカー等）。
        if !spec.outputs.is_empty() && slot < spec.outputs.len() {
            let out_role = spec.outputs[slot];
            if out_role == "positive" || out_role == "negative" {
                if out_role != role {
                    return None;
                }
                let key = spec
                    .roles
                    .iter()
                    .find(|(input_role, _)| *input_role == role)
                    .map(|(_, key)| *key)?;
                let value = node.inputs.get(key)?;
                match value {
                    Input::Lit(serde_json::Value::String(text)) => {
                        return if text.is_empty() { None } else { Some(text.clone()) };
                    }
                    _ => {}
                }
                if spec.kind == Kind::EncoderPorts {
                    if let Some(text) = self.text(value, depth + 1) {
                        return Some(text);
                    }
                }
                return self.conditioning(value, role, depth + 1);
            }
        }

        match spec.kind {
            Kind::Encoder | Kind::RoleText => {
                if spec.kind == Kind::RoleText && spec.role != Some(role) {
                    return None;
                }
                self.fields_text(node_id, spec)
            }
            Kind::Relay => {
                let next = self.relay_link(node, spec, slot)?;
                self.conditioning(&next, role, depth + 1)
            }
            Kind::RelayPorts => {
                if slot >= spec.outputs.len() || spec.outputs[slot] != role {
                    return None;
                }
                let key = spec
                    .roles
                    .iter()
                    .find(|(input_role, _)| *input_role == role)
                    .map(|(_, key)| *key)?;
                let next = node.inputs.get(key)?;
                self.conditioning(next, role, depth + 1)
            }
            Kind::CombineRoles => {
                // D-15: 両入力が同じ役割に解決できる場合のみ、入力順に連結する。
                let names = parts(node, spec);
                let present: Vec<&String> = names
                    .iter()
                    .filter(|name| node.inputs.get(*name).is_some())
                    .collect();
                if present.is_empty() {
                    return None;
                }
                if spec.required_all && present.len() != names.len() {
                    return None;
                }
                let mut texts = Vec::new();
                for name in names.iter().map(String::as_str) {
                    let Some(input) = node.inputs.get(name) else {
                        continue;
                    };
                    let text = match self.conditioning(input, role, depth + 1) {
                        Some(text) => text,
                        None => {
                            // D-16: 片方が text="" のエンコーダなら空テキストとして連結。
                            if self.is_empty_encoder(input) {
                                String::new()
                            } else {
                                return None;
                            }
                        }
                    };
                    texts.push(text);
                }
                let joined = texts.concat();
                if joined.is_empty() {
                    None
                } else {
                    Some(joined)
                }
            }
            Kind::Text | Kind::Concat | Kind::Dynamic => {
                let text = self.text(link, depth + 1)?;
                if text.is_empty() {
                    None
                } else {
                    Some(text)
                }
            }
            _ => None,
        }
    }

    fn relay_link(&self, node: &crate::graph::Node, spec: &table::Row, _slot: usize) -> Option<Input> {
        if let Some(key) = spec.conditioning {
            if !key.is_empty() {
                return node.inputs.get(key).cloned();
            }
        }
        node.inputs
            .values()
            .find(|value| matches!(value, Input::Link(..)))
            .cloned()
    }

    fn fields_text(&mut self, node_id: &str, spec: &table::Row) -> Option<String> {
        let node = self.graph.node(node_id)?;
        let mut texts: Vec<String> = Vec::new();
        for name in spec.fields {
            let Some(value) = node.inputs.get(*name) else {
                continue;
            };
            if let Some(text) = self.text(value, 0) {
                if !text.is_empty() {
                    texts.push(text);
                }
            }
        }
        if texts.is_empty() {
            return None;
        }
        let first = texts[0].clone();
        if texts.iter().any(|text| *text != first) {
            return None;
        }
        self.used.insert(node_id.to_string());
        Some(first)
    }

    fn text(&mut self, value: &Input, depth: usize) -> Option<String> {
        if depth > MAX_DEPTH {
            return None;
        }
        let Input::Link(node_id, slot) = value else {
            return match value {
                Input::Lit(serde_json::Value::String(text)) => Some(text.clone()),
                _ => None,
            };
        };
        let key = (node_id.clone(), *slot, MAX_DEPTH - depth);
        if let Some(entry) = self.text_memo.get(&key) {
            let text = entry.text.clone();
            let consumed = entry.consumed.clone();
            for id in consumed {
                self.used.insert(id);
            }
            return text;
        }
        let used_before = self.used.clone();
        let result = self.text_inner(value, depth);
        let consumed: Vec<String> = self.used.difference(&used_before).cloned().collect();
        self.text_memo.insert(
            key,
            MemoEntry {
                text: result.clone(),
                consumed,
            },
        );
        result
    }

    fn text_inner(&mut self, value: &Input, depth: usize) -> Option<String> {
        #[cfg(test)]
        {
            self.text_evaluations += 1;
        }
        match value {
            Input::Lit(serde_json::Value::String(text)) => Some(text.clone()),
            Input::Lit(_) => None,
            Input::Link(node_id, _) => {
                let node = self.graph.node(node_id)?;
                let spec = table::spec(&node.class_type)?;
                match spec.kind {
                    Kind::Text => {
                        for name in spec.fields {
                            let Some(raw) = node.inputs.get(*name) else {
                                continue;
                            };
                            if let Some(text) = self.text(raw, depth + 1) {
                                self.used.insert(node_id.clone());
                                return Some(text);
                            }
                        }
                        None
                    }
                    Kind::Dynamic => {
                        if let Some(Input::Lit(serde_json::Value::String(text))) =
                            node.inputs.get("populated_text")
                        {
                            self.used.insert(node_id.clone());
                            return Some(text.clone());
                        }
                        for name in spec.prefer {
                            if let Some(Input::Lit(serde_json::Value::String(text))) =
                                node.inputs.get(*name)
                            {
                                if !text.is_empty() {
                                    self.used.insert(node_id.clone());
                                    return Some(text.clone());
                                }
                            }
                        }
                        for name in spec.prefer {
                            let Some(raw) = node.inputs.get(*name) else {
                                continue;
                            };
                            if let Some(text) = self.text(raw, depth + 1) {
                                self.used.insert(node_id.clone());
                                return Some(text);
                            }
                        }
                        None
                    }
                    Kind::Concat => self.concat(node_id, node, spec, depth),
                    _ => None,
                }
            }
        }
    }

    fn concat(
        &mut self,
        node_id: &str,
        node: &crate::graph::Node,
        spec: &table::Row,
        depth: usize,
    ) -> Option<String> {
        let names = parts(node, spec);
        let mut values: Vec<String> = Vec::new();
        let mut present = false;
        for name in names.iter().map(String::as_str) {
            let Some(raw) = node.inputs.get(name) else {
                // D-17: 未接続パーツがある場合は連結全体を未抽出にする。
                if spec.strict_parts {
                    return None;
                }
                continue;
            };
            let text = self.text(raw, depth + 1)?;
            present = true;
            if text.is_empty() && !spec.strict_parts {
                continue;
            }
            values.push(text);
        }
        if !present {
            return None;
        }
        let delimiter = self.delimiter(node, spec, depth)?;
        self.used.insert(node_id.to_string());
        Some(values.join(&delimiter))
    }

    fn delimiter(
        &mut self,
        node: &crate::graph::Node,
        spec: &table::Row,
        depth: usize,
    ) -> Option<String> {
        let Some(key) = spec.delimiter_field else {
            return Some(spec.default_delimiter.to_string());
        };
        let raw = node.inputs.get(key).cloned();
        match raw {
            Some(link @ Input::Link(..)) => {
                // 深さを引き継ぐ（0 に戻すと区切り入力の循環で上限が効かない）。
                return match self.text(&link, depth + 1) {
                    Some(text) => Some(self.named_or_literal(spec, &text)),
                    // 区切りが未解決（循環・未対応ノード等）なら連結結果も決めない。
                    None => None,
                };
            }
            Some(Input::Lit(serde_json::Value::String(text))) => {
                // 明示された区切り（空文字列を含む）をそのまま使う。
                // 未指定（キーが無い）のときだけ既定値に落とす。
                return Some(self.named_or_literal(spec, &text));
            }
            _ => {}
        }
        Some(spec.default_delimiter.to_string())
    }

    fn named_or_literal(&self, spec: &table::Row, text: &str) -> String {
        if spec.class_type == "Text Concatenate (JPS)" {
            let lower = text.to_lowercase();
            if let Some((_, value)) = NAMED_DELIMITERS.iter().find(|(name, _)| *name == lower) {
                return (*value).to_string();
            }
        }
        text.to_string()
    }

    fn is_empty_encoder(&self, link: &Input) -> bool {
        let Input::Link(node_id, _) = link else {
            return false;
        };
        let Some(node) = self.graph.node(node_id) else {
            return false;
        };
        let Some(spec) = table::spec(&node.class_type) else {
            return false;
        };
        if !matches!(spec.kind, Kind::Encoder | Kind::EncoderPorts) {
            return false;
        }
        let mut saw_field = false;
        for name in spec.fields {
            let Some(value) = node.inputs.get(*name) else {
                continue;
            };
            saw_field = true;
            match value {
                Input::Lit(serde_json::Value::String(text)) if text.is_empty() => {}
                _ => return false,
            }
        }
        saw_field
    }

    fn unconnected(&mut self) -> Vec<String> {
        let mut ids: Vec<String> = self.graph.nodes.keys().cloned().collect();
        ids.sort_by_key(|id| node_id_key(id));
        let mut out: Vec<String> = Vec::new();
        let mut seen: BTreeSet<String> = BTreeSet::new();
        for id in ids {
            if self.used.contains(&id) {
                continue;
            }
            let node = &self.graph.nodes[&id];
            let Some(spec) = table::spec(&node.class_type) else {
                continue;
            };
            if !matches!(
                spec.kind,
                Kind::Encoder
                    | Kind::EncoderPorts
                    | Kind::RoleText
                    | Kind::Text
                    | Kind::Dynamic
                    | Kind::Concat
            ) {
                continue;
            }
            let saved = self.used.clone();
            let texts = self.texts_of_node(node, spec);
            self.used = saved;
            for text in texts {
                if !text.is_empty() && !seen.contains(&text) {
                    seen.insert(text.clone());
                    out.push(text);
                }
            }
        }
        out
    }

    fn texts_of_node(&mut self, node: &crate::graph::Node, spec: &table::Row) -> Vec<String> {
        match spec.kind {
            Kind::Concat => {
                let names = parts(node, spec);
                let mut values: Vec<String> = Vec::new();
                for name in names.iter().map(String::as_str) {
                    let Some(raw) = node.inputs.get(name) else {
                        continue;
                    };
                    let Some(text) = self.text(raw, 0) else {
                        return Vec::new();
                    };
                    if !text.is_empty() {
                        values.push(text);
                    }
                }
                if values.is_empty() {
                    return Vec::new();
                }
                match self.delimiter(node, spec, 0) {
                    Some(delimiter) => vec![values.join(&delimiter)],
                    None => Vec::new(),
                }
            }
            Kind::Dynamic => {
                if let Some(Input::Lit(serde_json::Value::String(text))) =
                    node.inputs.get("populated_text")
                {
                    return if text.is_empty() {
                        Vec::new()
                    } else {
                        vec![text.clone()]
                    };
                }
                for name in spec.prefer {
                    if let Some(Input::Lit(serde_json::Value::String(text))) = node.inputs.get(*name) {
                        if !text.is_empty() {
                            return vec![text.clone()];
                        }
                    }
                    if let Some(raw) = node.inputs.get(*name) {
                        if matches!(raw, Input::Link(..)) {
                            if let Some(text) = self.text(raw, 0) {
                                if !text.is_empty() {
                                    return vec![text];
                                }
                            }
                        }
                    }
                }
                Vec::new()
            }
            _ => {
                let mut texts = Vec::new();
                for name in spec.fields {
                    let Some(raw) = node.inputs.get(*name) else {
                        continue;
                    };
                    if let Some(text) = self.text(raw, 0) {
                        if !text.is_empty() {
                            texts.push(text);
                        }
                    }
                }
                texts
            }
        }
    }
}

fn parts(node: &crate::graph::Node, spec: &table::Row) -> Vec<String> {
    if !spec.parts.is_empty() {
        return spec.parts.iter().map(|name| (*name).to_string()).collect();
    }
    let Some(pattern) = spec.parts_pattern else {
        return Vec::new();
    };
    let mut names: Vec<String> = node
        .inputs
        .keys()
        .filter(|name| matches_pattern(pattern, name))
        .cloned()
        .collect();
    if spec.parts_sort == Some("numeric") {
        names.sort_by_key(|name| {
            name.chars()
                .filter(|c| c.is_ascii_digit())
                .collect::<String>()
                .parse::<u64>()
                .unwrap_or(0)
        });
    } else {
        names.sort();
    }
    names
}

/// 表の `parts_pattern` を正規表現なしで判定する。
fn matches_pattern(pattern: &str, name: &str) -> bool {
    match pattern {
        r"^text_[a-z]$" => {
            name.len() == 6 && name.starts_with("text_") && name.as_bytes()[5].is_ascii_lowercase()
        }
        r"^string_\d+$" => name
            .strip_prefix("string_")
            .map(|rest| !rest.is_empty() && rest.bytes().all(|b| b.is_ascii_digit()))
            .unwrap_or(false),
        r"^conditioning\d+$" => name
            .strip_prefix("conditioning")
            .map(|rest| !rest.is_empty() && rest.bytes().all(|b| b.is_ascii_digit()))
            .unwrap_or(false),
        _ => false,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::graph::{Graph, Input, Node};
    use std::collections::BTreeMap;

    fn node(class_type: &str, inputs: BTreeMap<String, Input>) -> Node {
        Node {
            class_type: class_type.to_string(),
            inputs,
        }
    }

    fn deep_diamond(depth: usize) -> Graph {
        let mut nodes = BTreeMap::new();
        let mut order = vec!["0".to_string()];
        nodes.insert("0".to_string(), node("Mystery", BTreeMap::new()));
        for i in 1..=depth {
            let mut inputs = BTreeMap::new();
            inputs.insert("string_a".to_string(), Input::Link((i - 1).to_string(), 0));
            inputs.insert("string_b".to_string(), Input::Link((i - 1).to_string(), 0));
            inputs.insert("delimiter".to_string(), Input::Lit(serde_json::json!(",")));
            let id = i.to_string();
            nodes.insert(id.clone(), node("StringConcatenate", inputs));
            order.push(id);
        }
        let mut clip_inputs = BTreeMap::new();
        clip_inputs.insert("text".to_string(), Input::Link(depth.to_string(), 0));
        nodes.insert("a".to_string(), node("CLIPTextEncode", clip_inputs));
        let mut sampler_inputs = BTreeMap::new();
        sampler_inputs.insert("positive".to_string(), Input::Link("a".to_string(), 0));
        nodes.insert("c".to_string(), node("KSampler", sampler_inputs));
        order.push("a".to_string());
        order.push("c".to_string());
        Graph {
            fmt: "prompt",
            nodes,
            order,
        }
    }

    #[test]
    fn shared_dag_beyond_depth_limit_is_memoized() {
        // 深さ上限を超える共有 DAG でも、メモが深さ上限で無効化されない。
        // 無効化されると 2^70 回の評価になり終わらない。
        let depth = 70;
        let graph = deep_diamond(depth);
        let mut resolver = Resolver::new(&graph);
        let resolution = resolver.resolve();
        assert!(!resolution.extracted());
        // 未接続テキストの回収で各ノードを深さ 0 から引き直すぶんは O(depth^2)。
        assert!(
            resolver.text_evaluations <= depth * depth + 2 * depth + 16,
            "text_evaluations={}",
            resolver.text_evaluations
        );
        assert!(
            resolver.conditioning_evaluations <= 16,
            "conditioning_evaluations={}",
            resolver.conditioning_evaluations
        );
    }
}
