# sdPromptExtractLibrary

生成元ごとの positive / negative 抽出（特に ComfyUI グラフの辿り）の意味論を
1 か所で定義する共通ライブラリ。仕様は
[`docs/prompt-extract-library-spec.md`](docs/prompt-extract-library-spec.md)（v0.1、REQ-L1〜L14）。

- 置き場：独立リポジトリ（決定 U-L1）。fast_meta の中には入れない。
- 層：fast_meta の**上位の解釈層**。入力はレコード群（keyword／Source／本文）で、
  画像ファイルの読み取り・チャンク解析はしない（REQ-L1）。
- 実装：Python（Phase 1）と Rust（Phase 2、`rust/`）。JavaScript（aiMetaViewer）は
  Phase 3。Rust は importer の §6 実装を置き換える（`sdGalleryImporter` が
  `rust/` をパス依存で使う）。
- **semantics_version：初版 `0.1.0`、現行 `0.2.5`**（変遷: 0.2.0 = Phase 2 移行、
  0.2.1 = CR 連結のウィジェット順、0.2.2 = JPEG COM の NovelAI JSON、0.2.3/0.2.4 =
  JSON 境界・循環の堅牢化、0.2.5 = JPEG COM の JSON 横展開と評価の最適化。
  `src/prompt_extract/version.py`・`rust/src/version.rs`・
  `fixtures/*/*.json` の `expected.semantics_version` が同じ値）。
  配布物の版（`pyproject.toml`・`__version__`・`rust/Cargo.toml` の `0.2.4`）は
  semantics_version とは別系統で、リリース時に上げる。
- 進捗：Phase 0（実サンプル棚卸し＋フィクスチャ初版）と Phase 1（Python 実装＋
  フィクスチャ適合）が完了。棚卸しは [`docs/phase0-inventory.md`](docs/phase0-inventory.md)、
  実装上の判断は [`docs/decisions.md`](docs/decisions.md)、検証は
  [`docs/verification.md`](docs/verification.md)。
- 実物での裏取り：importer DB の `prompt_hash` **33,183 件すべてと一致**（`docs/verification.md` §0）。
- JPEG COM（0xFE）の本文は、NovelAI 設定 JSON（PNG の `Comment` と同じ `prompt`／`uc`）、
  ComfyUI の prompt／workflow JSON、SwarmUI JSON を対象にする（構造確認を通過したものだけ）。
- 初版に含める表の追加（実プロンプトで裏取りしたもの）: `KSampler //Inspire`、
  `CR Combine Prompt`、`CR Text Concatenate`、`WeiLinComfyUIPromptAllInOneNeg`。
  裏取りできないノード（`KSampler Adv. (Efficient)`・カスタム guider 等）は入れず、
  未抽出として返す。

## 使い方

```python
from prompt_extract import Record, extract

result = extract([
    Record(source="PngText", keyword="Description", body="1girl, solo"),
    Record(source="PngText", keyword="Comment", body='{"prompt": "...", "uc": "..."}'),
])
result.source             # 'novelai'
result.pos                # 原文のまま（未抽出は None）
result.neg                # 無ければ空文字列
result.status             # 'extracted' / 'unextracted'
result.provenance         # {'kind': 'novelai.comment_uc'}
result.unconnected_texts  # 役割を決められなかったテキスト
result.semantics_version  # '0.2.5'
```

`extract_dict([...])` は同じ内容を仕様 §1.3 の dict 構造で返す。dict のレコード
（`{"source": ..., "keyword": ..., "body": ...}`）も受け取れる。

インストールせずに使う場合：

```bash
PYTHONPATH=src python3 -c "from prompt_extract import extract; print(extract([]).as_dict())"
```

## 出力（仕様 §1.3）

| フィールド | 内容 |
|---|---|
| `source` | `novelai` / `comfyui` / `a1111` / `swarmui` / `invokeai` / `unknown` / `none` / `error` |
| `pos` / `neg` | 原文のままの文字列。未抽出は `null`、neg 無しは `""` |
| `status` | `extracted`（pos が取れた）／`unextracted` |
| `provenance` | `{"kind": ...}`＋未抽出理由 `reason`、複数アンカーの `anchors` |
| `unconnected_texts` | 役割を決められなかったテキストノードの本文（推測で埋めない） |
| `semantics_version` | 抽出意味論の版（現在 `0.2.5`） |

## 仕組み（要点）

0. **JSON の受理範囲は importer と同じ**：`serde_json` が拒否する bare `NaN` /
   `Infinity` を含む本文は JSON として扱わない（`reason=unparsable`）。
1. **レコードの振り分け**（importer §6.1・§6.7 の規範）：NovelAI → ComfyUI →
   A1111 → SwarmUI → InvokeAI の優先順位で「最初に pos が取れた候補」を採る。
   XMP 由来のレコードは振り分け対象外。
2. **ComfyUI のグラフ**は `prompt`（API 形式）と `workflow`（UI 形式）の両方を
   共通のグラフ表現へ正規化してから辿る（`src/prompt_extract/graph.py`）。
3. **ノード意味論は表だけが持つ**（`src/prompt_extract/table.py`、REQ-L8）。
   表に無い `class_type` は辿らない（推測しない）。
4. **アンカー**：`KSampler` / `KSamplerAdvanced` / `SamplerCustom` /
   `SamplerCustomAdvanced`（`guider` 経由）など。複数アンカーは全一致なら採用、
   不一致なら未抽出（§4.3）。
5. **条件付けの結合**（U-L6）：`ConditioningConcat` / `ImpactConcatConditionings` /
   `ConditioningCombine` は、両入力が同じ役割に解決できたときだけ入力順に連結する。
   混在・未解決があれば未抽出。
6. **連結内の空エンコーダ**（U-L10）：結合ノードの片方が `text=""` の
   CLIPTextEncode なら空テキストとして連結し、全部空のときだけ未抽出。
7. **CR 連結ノードの空パーツ**（U-L11）：CR Combine Prompt／CR Text Concatenate は
   空パーツも区切り込みで連結し、未接続パーツがあるときだけ未抽出。
8. **parameters フォールバック**：グラフから 1 件も取れない場合に限り、同梱の
   `parameters` を A1111 形式として解釈する（REQ-L11）。

表への追加は「実コードの `NODE_CLASS_MAPPINGS` キー、または実プロンプトでの
裏取り」が条件（§4.2）。各行の根拠は `NodeSpec.verified` に書いてある。

## 検証

```bash
# Python: フィクスチャ適合（1 件でも不一致なら終了コード 1）
PYTHONPATH=src python3 -m prompt_extract conformance

# Python: 単体テスト
PYTHONPATH=src python3 -m unittest discover -s tests

# Python: フィクスチャが採取物から再現できるか（採取元がある環境のみ）
python3 tools/build_fixtures.py --check

# Rust: 同じフィクスチャ集に全件適合（Python と同じ意味論）
cd rust && cargo test && cargo run --quiet -- conformance
```

## 構成

```
docs/
  prompt-extract-library-spec.md   仕様（正本の複製）
  phase0-inventory.md              Phase 0 棚卸し（生成元×ケース×有無、不足素材）
  decisions.md                     実装上の判断と未解決事項
  goal-package.md                  このリポジトリの作業指示（/goal 用パッケージ）
fixtures/
  novelai/ a1111/ swarmui/ invokeai/ comfyui/ jpeg-com/    JSON 1 件 1 ファイル（ファイル名＝ケース ID、全 49 件）
src/prompt_extract/
  records.py    レコード群（入力）
  flat.py       フラット形式の抽出と候補の振り分け
  graph.py      prompt／workflow の正規化
  table.py      ノード意味論の表
  resolver.py   テーブル駆動のテキスト解決器
  extract.py    抽出の入口（優先順位・フォールバック・出力）
  conformance.py フィクスチャ適合ランナー
  version.py    semantics_version
tests/          単体テスト（unittest）
tools/
  fixture_manifest.json  フィクスチャの採取元
  build_fixtures.py      フィクスチャの再生成
  measure_section8.py    §8 移行前実測（DB 読み取り専用）
rust/
  Cargo.toml            クレート prompt_extract（lib + conformance バイナリ）
  src/                  records / flat / graph / table / resolver / extract / conformance
  tests/conformance.rs  フィクスチャ全件適合テスト
```

## 対象外（仕様 §5）

画像ファイルの解析（fast_meta と利用側）、segment 化・repeat・LLM 採点
（importer／triage）、生成パラメータの構造化。
