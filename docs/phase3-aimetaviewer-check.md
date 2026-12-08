# Phase 3: aiMetaViewer（JavaScript）のフィクスチャ適合確認

- 作成日: 2026-12-08
- ライブラリ: `semantics_version = 0.2.0`（U-L6・U-L10・U-L11 を含む。Python/Rust は 41/41 適合）
- 確認対象: `/mnt/c/github/aiMetaViewer/extension/comfyui_parser.js`（現行実装、変更なし）
- 目的: ライブラリのフィクスチャ 41 件を aiMetaViewer の現行抽出ロジックに通し、
  適合／不適合と原因を整理したうえで、進化したロジックの取り込み要否を判断材料付きで示す。
- 本作業は確認と報告のみ。aiMetaViewer のファイルは変更していない。

## 1. 方法

- 各フィクスチャの入力レコードから `prompt`（API 形式）または `workflow`（UI 形式）を
  取り出し、`ComfyUIParser.summarize({prompt}|{workflow})` に渡した。
- aiMetaViewer は bare `NaN`／`Infinity` を `null` に置換してから `JSON.parse` する
  （`comfyui_parser.js` の `relaxNonFiniteJson` と同じ規則）。ハーネス側で同じ置換を行った。
- 比較規則:
  - `pos` は「期待値が `null` なら JS の positive が空」「そうでなければ期待値が
    JS の positive のいずれかと完全一致」
  - `neg` も同様（期待値 `""` は常に一致扱い）
  - `unconnected_texts` は期待値の各本文が JS の unconnected に含まれること
- 追加で、完全一致しない場合は「前後の空白を除いて一致するか」も記録した
  （aiMetaViewer は表示用に trim するため）。
- フラット形式（NovelAI／SwarmUI／InvokeAI）は `summarize` の対象外。A1111 のみ
  `parseA1111Parameters` で別途比較した。

## 2. 結果サマリ（41 件）

| 区分 | 件数 | 内容 |
|---|---|---|
| 完全一致 | **15** | pos/neg/unconnected が期待値と完全一致 |
| 空白のみの差（意味論は一致） | **4** | trim すると一致（A1111 は `parseA1111Parameters` で比較） |
| pos/neg は一致、unconnected の分類が違う | **1** | `comfyui-prompt-unconnected-text`（JS は未接続テキストも positive に列挙） |
| 構造的な不適合 | **17** | §3.1〜§3.4 の内訳（U-L6 6／U-L11 5／§4.3 3／フォールバック 3） |
| 比較対象外（フラット形式） | **4** | NovelAI／SwarmUI／InvokeAI は pos/neg 抽出 API が無い。`aimv-structured-parameters` は期待値が SwarmUI 由来 |
| 合計 | **41** | |

意味論が一致しているのは **20 件（15＋4＋1 の pos/neg 部分）**。
残り 17 件は §3 の原因による差で、ライブラリ側の意味論（U-L6／U-L11／§4.3／
フォールバック）に JS が追随していないことによる。

## 3. 不適合の原因切り分け（17 件）

### 3.1 U-L6: 結合ノードの役割規則 — 6 件

| フィクスチャ | ライブラリの期待 | aiMetaViewer の出力 |
|---|---|---|
| `comfyui-prompt-conditioning-concat` | 入れ子を連結した 1 本 | 部品 3 件を別々の positive |
| `comfyui-prompt-impact-concat` | 3 入力の連結 1 本 | 部品 3 件を別々の positive |
| `comfyui-prompt-conditioning-combine` | `first partsecond part` | 部品 2 件を別々（順序も逆） |
| `comfyui-prompt-conditioning-concat-one-empty` | 空を飛ばして連結 1 本 | 部品 3 件を別々 |
| `aimv-zeroed-combine-branch` | 未抽出（ZeroOut 入力は未解決） | positive 1 件（`shared prompt`）を抽出 |
| `comfyui-prompt-conditioning-combine-mixed-role` | 未抽出（役割混在） | positive 2 件・negative 1 件を抽出 |

原因: JS は結合ノードを「部品の列挙」として扱い、**連結しない**。また
役割の混在・未解決入力を理由に**未抽出にしない**。

### 3.2 U-L11: CR Combine Prompt／CR Text Concatenate — 5 件

| フィクスチャ | ライブラリの期待 | aiMetaViewer の出力 |
|---|---|---|
| `comfyui-prompt-cr-combine-prompt`（実物） | 4 パーツを区切りで連結した 1 本 | パーツ 4 件を別々の positive |
| `comfyui-prompt-cr-combine-empty-part` | `a,,c,d` | positive なし（negative のみ） |
| `comfyui-prompt-cr-text-concat-empty-part` | `a \| ` | positive なし（negative のみ） |
| `comfyui-prompt-cr-combine-unconnected-part` | 未抽出 | positive なし・negative あり（未抽出時の neg の扱いが違う） |
| `comfyui-prompt-cr-text-concat-unconnected-part` | 未抽出 | 同上 |

原因: JS の解決器表に `CR Combine Prompt`／`CR Text Concatenate` が無い
（`comfyui_parser.js` に該当エントリが存在しない）。CR Combine はパーツを
別々の positive として列挙する。

### 3.3 複数アンカー（§4.3）— 3 件

| フィクスチャ | ライブラリの期待 | aiMetaViewer の出力 |
|---|---|---|
| `aimv-concat-shapes` | 未抽出（アンカー不一致） | 2 アンカーの結果を別々に列挙 |
| `comfyui-prompt-multi-anchor-mismatch` | 未抽出 | positive 2・negative 2 |
| `comfyui-prompt-multi-anchor-unresolved` | 未抽出 | positive 1・negative 1・unconnected 3 |

原因: JS は複数アンカーの一致・不一致を判定せず、アンカーごとの結果を列挙する。
ライブラリは「全アンカーが同一ペアのときだけ採用、不一致は未抽出」（U-L2／§4.3）。

### 3.4 parameters フォールバック（REQ-L11）— 3 件

| フィクスチャ | ライブラリの期待 | aiMetaViewer の出力 |
|---|---|---|
| `aimv-sdprompt-reader-fallback` | A1111 セクションへフォールバック | positive なし（フォールバックの概念なし） |
| `comfyui-prompt-parameters-fallback` | フォールバック本文 | グラフから別の本文を抽出（953 文字） |
| `comfyui-workflow-parameters-fallback` | フォールバック本文（445 文字） | workflow から別の本文（72 文字） |

原因: JS の `summarize` はグラフだけを見て、同梱 `parameters` へのフォールバックを
行わない（`parameters` は別経路で表示する）。

### 3.5 フラット形式（summarize の対象外）— 4 件

| フィクスチャ | 状態 |
|---|---|
| `novelai-description-with-uc` | NovelAI の pos/neg 抽出 API が無い（表示はある） |
| `swarmui-image-params` | SwarmUI の pos/neg 抽出 API が無い |
| `invokeai-metadata` | InvokeAI の pos/neg 抽出 API が無い |
| `aimv-structured-parameters` | グラフは未解決で、期待値は SwarmUI の `parameters` 由来。`summarize` は空 |

A1111 は `parseA1111Parameters` で比較でき、**trim すると一致**した（3.5 ではなく §2 の
「空白のみの差」に計上）。

## 4. 進化したロジックごとの取り込み要否

「要／不要／要検討」は**判断材料の整理**であり、最終判断は aiMetaViewer 側の
表示ポリシーを持つ利用側が行う（本 dispatch では決めない）。

| 進化したロジック | 取り込み | 理由 | 影響範囲の目安 |
|---|---|---|---|
| **U-L6**（結合ノードを同一役割のとき連結） | **要検討** | ライブラリ／importer と同じ 1 本の pos/neg を作るなら必要。表示専用なら「部品の列挙」のほうが情報量が多く、現状でも実害が小さい | E: の層化抽出 13,893 枚で結合ケース **109 件**（pixiv_ai 17／download 92）。U-L6 で新規抽出 **58 件**。DB コーパスは 0 件 |
| **U-L10**（連結内の空エンコーダを "" 扱い） | **要検討** | U-L6 と一体の規則。単独では意味が薄い | 13,893 枚で **5 件**（結合の入力に `text=""` の CLIPTextEncode を含むページ） |
| **U-L11**（CR Combine／CR Text Concatenate の空・未接続） | **要検討** | JS は 2 ノード自体を解決していない。実使用は CR Combine が多く、パーツ列挙より 1 本のプロンプトが欲しいなら必要。空パーツ・未接続パーツの実例は 0 件 | DB コーパスで `CR Combine Prompt` **552 ページ**、`CR Text Concatenate` **36 ページ**（後者は prompt が `NaN` で workflow 側）。空パーツ・未接続は実物 0 件 |
| **0.2.0 の §4.3（複数アンカーの一致規則）** | **要検討** | 表示は「アンカーごとの列挙」が有用な場面もある。importer／triage と `prompt_hash` を突き合わせるなら、不一致を未抽出にする規則が必要 | DB コーパスで 2 アンカー以上のページ **177**（一致 110／不一致 62／未取得 5）。JS は不一致でも抽出する |
| **0.2.0 の parameters フォールバック** | **要検討** | JS はグラフのみを見る。フォールバックを入れると、グラフで取れないページの表示が変わる | DB コーパスでフォールバック経路 **1,237 ページ**（いずれも本文は importer と同一のハッシュ） |
| **Rust 実装との同一意味論（コード共有）** | **不要** | 仕様 §1.1 のとおり aiMetaViewer はコード共有せず、フィクスチャ適合で足並みを揃える方針 | —（適合の現状: 完全一致 15／空白差 4／unconnected 差 1／構造差 17／対象外 4） |
| **空白の正規化の撤廃**（REQ-L3） | **要検討** | JS は表示用に trim・改行除去を行う。`prompt_hash` をライブラリと一致させる用途では、原文を保持する必要がある | 全フィクスチャのうち 5 件で空白差を確認（A1111・複数アンカー一致・workflow・`KSampler //Inspire`・未接続テキスト） |

補足: U-L6／U-L10／U-L11 の実装はライブラリの `docs/decisions.md` D-15〜D-17、
§4.3 は仕様 §4.3（U-L2）、フォールバックは REQ-L11 に対応する。

## 5. 実物が無い・確認できないもの

- aiMetaViewer には NovelAI／SwarmUI／InvokeAI の **pos/neg 抽出 API が無い**ため、
  該当 3 フィクスチャは比較不能（表示用のセクション出力はあるが、抽出結果ではない）。
- aiMetaViewer のフィクスチャ（`tests/metadata/fixtures/comfyui_prompt_fixtures.cjs`）は
  ライブラリ側に取り込み済みで、そのうち 10 件は本確認でも一致または既知の差に分類できた。
- JS の「未接続テキスト」の定義はライブラリと異なる（JS は未接続も positive に列挙する
  場合がある）。表示ポリシー上の意図差かどうかは aiMetaViewer 側の資料が無く未確認。

## 6. 再現方法

- ハーネス（ローカルのみ、リポジトリには置いていない）:
  1. `fixtures/` の JSON を列挙
  2. `prompt` か `workflow` のレコードを取り出し、`relaxNonFiniteJson` 相当の置換後に
     `JSON.parse` → `ComfyUIParser.summarize(...)`
  3. §1 の比較規則で期待値と突き合わせ、区分を集計
- 実行環境: Node.js v22、aiMetaViewer の `extension/comfyui_parser.js` を直接 require。
- 実サンプルの外部送信は行っていない。DB への書き込みも行っていない。

## 7. 未決（本 dispatch では決めない）

1. U-L6／U-L10／U-L11／§4.3／フォールバックを aiMetaViewer に取り込むか
   （表示ポリシーと、`prompt_hash` 照合への用途の有無で変わる）。
2. 空白の正規化（trim・改行除去）を維持するか、原文保持に変えるか
   （`prompt_hash` を扱うかどうかで変わる）。
3. JS の「未接続テキストも positive に列挙する」挙動が意図かどうか
   （aiMetaViewer 側の表示仕様の確認が必要）。
