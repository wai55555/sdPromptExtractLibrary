# sdPromptExtractLibrary

画像メタデータの生成元ごとの positive / negative 抽出（特に ComfyUI グラフの辿り）の
意味論を 1 か所で定義する共通ライブラリ。Python と Rust の実装を持ち、同じフィクスチャ集に
全件適合することを条件とする。仕様は
[`docs/prompt-extract-library-spec.md`](docs/prompt-extract-library-spec.md)（正本）。

- 層：画像メタデータ読み取り層の**上位の解釈層**。入力はレコード群（`source`／`keyword`／
  `body`）で、画像ファイルの読み取り・チャンク解析はしない（REQ-L1）。
- 実装：Python（`src/prompt_extract/`）と Rust（`rust/`、クレート `prompt_extract`）。
  意味論の正本は仕様書＋フィクスチャ集で、コード同士を正本にしない。
- **semantics_version：`0.2.6`**（`src/prompt_extract/version.py`・`rust/src/version.rs`・
  `fixtures/*/*.json` の `expected.semantics_version` が同じ値）。
  配布物の版（`pyproject.toml`・`__version__`・`rust/Cargo.toml`・`rust/Cargo.lock`）も
  `0.2.6` に揃えている。
- フィクスチャ：54 件（実サンプル由来・縮約・合成グラフ・既存実装の回帰ケースからの移植）。
- **JPEG COM（0xFE）の本文**は NovelAI 設定 JSON（`prompt`／`uc`）、ComfyUI の
  prompt／workflow JSON、SwarmUI の `sui_image_params` JSON、A1111 形式テキストを対象にする。
  **ComfyUI／SwarmUI の JSON が実物の JPEG COM に入っている画像は確認されていない
  （実物未確認）。** この拡張は合成フィクスチャのみで固定している。
- 表に無いノードは辿らない（推測しない）。`KSampler //Inspire`・`CR Combine Prompt`・
  `CR Text Concatenate`・`WeiLinComfyUIPromptAllInOneNeg` などは実サンプルで裏取りして追加した。
  各行の根拠は `src/prompt_extract/table.py` の `verified` にある。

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
result.semantics_version  # '0.2.6'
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
| `semantics_version` | 抽出意味論の版（現在 `0.2.6`） |

## 仕組み（要点）

0. **JSON の受理範囲**：`serde_json` が拒否する bare `NaN` / `Infinity` を含む本文は
   JSON として扱わない（`reason=unparsable`）。非有限数・単独サロゲート・範囲外整数・深すぎる
   入れ子も拒否し、Python と Rust の境界を揃えている。
1. **レコードの振り分け**（仕様 §3）：NovelAI → ComfyUI → A1111 → SwarmUI → InvokeAI の
   優先順位で「最初に pos が取れた候補」を採る。XMP 由来のレコードは振り分け対象外。
2. **ComfyUI のグラフ**は `prompt`（API 形式）と `workflow`（UI 形式）の両方を共通のグラフ
   表現へ正規化してから辿る（`src/prompt_extract/graph.py`）。workflow とみなすには `nodes`
   にノードらしい要素が最低 1 つ必要（空配列・非ノード要素は workflow とみなさない）。
3. **ノード意味論は表だけが持つ**（`src/prompt_extract/table.py`、REQ-L8）。
4. **アンカー**：`KSampler` / `KSamplerAdvanced` / `SamplerCustom` /
   `SamplerCustomAdvanced`（`guider` 経由）など。複数アンカーは全一致なら採用、
   不一致なら未抽出（§4.3）。
5. **条件付けの結合**（D-15）：`ConditioningConcat` / `ImpactConcatConditionings` /
   `ConditioningCombine` は、両入力が同じ役割に解決できたときだけ入力順に連結する。
   混在・未解決があれば未抽出。
6. **連結内の空エンコーダ**（D-16）：結合ノードの片方が `text=""` の CLIPTextEncode なら
   空テキストとして連結し、全部空のときだけ未抽出。
7. **CR 連結ノードの空パーツ**（D-17）：CR Combine Prompt／CR Text Concatenate は
   空パーツも区切り込みで連結し、未接続パーツがあるときだけ未抽出。
8. **parameters フォールバック**：グラフから 1 件も取れない場合に限り、同梱の
   `parameters` を A1111 形式として解釈する（REQ-L11）。
9. **JPEG COM**：NovelAI 設定 JSON・ComfyUI prompt／workflow JSON・SwarmUI JSON・A1111 形式を
   同じ本文からすべて集め、優先順位で採否を決める（上位候補が不成立でも下位候補を落とさない）。

表への追加は「実コードの `NODE_CLASS_MAPPINGS` キー、または実サンプルでの裏取り」が条件
（§4.2）。各行の根拠は `NodeSpec.verified` に書いてある。

## 検証

```bash
# Python: フィクスチャ適合（1 件でも不一致なら終了コード 1）
PYTHONPATH=src python3 -m prompt_extract conformance

# Python: 単体テスト
PYTHONPATH=src python3 -m unittest discover -s tests

# フィクスチャが manifest から再生成できることの確認
python3 tools/build_fixtures.py --check

# Rust: 同じフィクスチャ集に全件適合（Python と同じ意味論）
cd rust && cargo test && cargo run --quiet -- conformance
```

## 構成

```
docs/
  prompt-extract-library-spec.md   仕様（正本）
  decisions.md                     実装上の判断（D-1〜）と未解決事項
  verification.md                  検証方法と結果の要約
fixtures/
  a1111/ comfyui/ invokeai/ jpeg-com/ novelai/ swarmui/
                                    JSON 1 件 1 ファイル（ファイル名＝ケース ID、全 54 件）
src/prompt_extract/
  records.py     レコード群（入力）
  flat.py        フラット形式の抽出と候補の振り分け
  graph.py       prompt／workflow の正規化
  table.py       ノード意味論の表
  resolver.py    テーブル駆動のテキスト解決器
  extract.py     抽出の入口（優先順位・フォールバック・出力）
  conformance.py フィクスチャ適合ランナー
  version.py     semantics_version
tests/           単体テスト（unittest）
tools/
  fixture_manifest.json  全フィクスチャの入力レコード（inline_records）
  build_fixtures.py      期待値の生成と再生成チェック
  measure_section8.py    保存済みの抽出結果との比較計測（DB パスは引数／環境変数）
rust/
  Cargo.toml            クレート prompt_extract（lib + conformance バイナリ）
  Cargo.lock
  src/                  records / flat / graph / table / resolver / extract / conformance / version
  tests/
    conformance.rs      フィクスチャ全件適合テスト
    jpeg_com_novelai.rs JPEG COM の抽出テスト
    json_boundaries.rs  JSON 境界・深さ・メモ化・workflow 判定のテスト
```

## 対象外（仕様 §5）

画像ファイルの解析（メタデータ読み取り層と利用側）、segment 化・repeat・LLM 採点（利用側）、
生成パラメータの構造化。
