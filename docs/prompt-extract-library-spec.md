# 共通 pos/neg 抽出ライブラリ 仕様書

## 0. 本書の位置づけ

- 目的：画像メタデータの生成元ごとの positive / negative 抽出（特に ComfyUI グラフの辿り）の**意味論を 1 か所で定義し、各言語の実装が同じフィクスチャ集で適合する**形にする。
- 本書はこのリポジトリの正本である。実装（Python・Rust）は本書とフィクスチャ集に従う。
- 本書は仕様のみを定める。個別の実装判断は `docs/decisions.md`、検証方法と結果は `docs/verification.md` に置く。

## 1. 利用側と前提

### 1.1 利用側（想定）

本ライブラリは画像メタデータを扱う任意の利用側から使われる共通ライブラリである。利用側は言語を問わず、画像から切り出したレコード群を渡して抽出結果を受け取る。

| 入力の形 | 本ライブラリへの期待 |
|---|---|
| 画像メタデータ読み取り層が返すレコード群 | 生成元の判定と pos/neg の抽出を一箇所の意味論で行う |
| テキストから復元したレコード群 | 同じ抽出規則で pos/neg を得て、保存済みの `prompt_hash` などと照合する |
| ブラウザー等でメタデータを直接読む実装 | コード共有はしない。フィクスチャ適合（§7）で意味論の一致を担保する |

### 1.2 層の位置（REQ-L1）

- 本ライブラリは画像メタデータ読み取り層の**上位の解釈層**とする。読み取り層の中には入れない。
  - 読み取り層の責務は構造抽出まで（レコードの切り出し）。pos/neg への分解・生成元の判定は読み取り層の機能ではない。
  - 理由：読み取り層は「メタデータが無い大多数の画像で重い仕事をしない」負ケース原則で設計される。グラフ解釈のような解釈コストを下層へ入れない。
- 入力は「レコード群」（由来 Source・keyword・本文の組）に統一する。画像ファイルの読み取り・チャンク解析は本ライブラリの責務外。
  - テキストから読む利用側は、テキスト → レコード群の復元を利用側で行い、本ライブラリにはレコード群で渡す。

### 1.3 出力（REQ-L2）

抽出結果は次の構造で返す（言語ごとの型は実装側で対応させる）：

- `source`：判定した生成元（`novelai` / `comfyui` / `a1111` / `swarmui` / `invokeai` / `unknown` / `none` / `error`）
- `pos` / `neg`：文字列。取れない場合は「未抽出」を状態で表し、空文字列と混同しない
- `status`：`extracted`（pos が取れた）／`unextracted`（pos が取れない）。neg が無い場合は pos が取れていれば `extracted` とし、neg は空文字列
- `provenance`：どの候補・どの経路で取れたかを表す dict。`kind`（例：`comfyui.prompt` / `comfyui.workflow` / `comfyui.parameters_fallback` / `novelai.comment_uc`）を常に持ち、未抽出の理由は `reason`、複数アンカーがあるときはアンカーごとの解決結果を `anchors` に入れる（D-1）。利用側がログ・表示で由来を出すために必須とする
- `unconnected_texts`：役割（pos/neg）を決められなかったテキストノードの本文一覧。役割を推測で埋めた結果は返さない（§4.4）
- `semantics_version`：抽出意味論の版（§8）。結果と一緒に必ず返す

## 2. 共通原則

### 2.1 正規化をしない（REQ-L3）

- pos/neg の文字列は原文のまま返す。空白・タグ順・表記の正規化は一切しない（D-24）。
- `prompt_hash` の定義は従来どおり（`SHA-256(pos || "\x00" || negative)`、UTF-8、小文字 16 進）とし、本ライブラリは変更しない。

### 2.2 失敗で全体を止めない（REQ-L4）

- 1 件の抽出失敗（壊れた JSON、辿りの不成立等）はその件を `unextracted` として返し、例外で呼び出し側の処理全体を止めない。

### 2.3 表示ポリシーを持たない（REQ-L5）

- 本ライブラリは辿りのロジックだけを持つ。利用側固有の表示判断（生成シグナルによる表示可否、未接続テキストの見せ方等）は入れない。
- 「テキストプロンプトが存在しないワークフロー」（例：画像条件付けのみの復元系）は、ライブラリ側では `unextracted` ＋理由として返し、それを表示対象にするかは利用側が決める。

## 3. フラット形式と候補の振り分け（REQ-L6）

### 3.1 対象と優先順位

- フラット形式の抽出元は NovelAI / A1111 / SwarmUI / InvokeAI とする。
- 複数候補の優先順位は **NovelAI → ComfyUI → A1111 → SwarmUI → InvokeAI** とし、「最初に pos が取れた候補」を採る。
- 判定できた生成元はあるが pos が取れない場合は、優先順位が最も上位の判定できた生成元を `source` にし、`status=unextracted` とする（D-9）。
- XMP 由来のレコードは振り分け対象外（判定にも使わない）。

### 3.2 生成元ごとの規則

- **NovelAI**：`PngText` の `Description` 本文を pos の候補、`Comment` JSON の `prompt` を pos、`uc` を neg とする。`Comment` は `prompt` または `uc` キーを持つ JSON オブジェクトのときだけ NovelAI と判定する。`Description` 単独では判定しない。
- **A1111**：`parameters` テキストを行分割し、`Negative prompt:` 行で pos と neg に分ける。末尾の `Steps:` 行は除く。`Negative prompt:` または末尾 `Steps:` のどちらかがあれば A1111 形式とみなす（D-2・D-5 も参照）。
- **SwarmUI**：`sui_image_params` を持つ JSON オブジェクトの `prompt` を pos、`negativeprompt` を neg とする。`parameters` レコードが JSON の場合は A1111 として解釈しない。
- **InvokeAI**：`invokeai_metadata` の `positive_prompt` を pos、`negative_prompt` を neg とする。旧 `sd-metadata` 形式は対象外（D-21）。
- 生成元を判定できず、`Description` がある場合は `source=unknown`・`provenance.kind=unknown.description` として pos に採用する。ただし他の生成元が判定できている場合は採用しない。
- `prompt` キー・`workflow` キーは、本文の JSON 解析成否と独立に ComfyUI と判定する（D-10）。ただし `workflow` の JSON が workflow の構造（§3.3）を満たさない場合は判定に使わない（D-36）。

### 3.3 ComfyUI 候補の構造判定

- **API 形式 `prompt`**：空でない JSON オブジェクトで、全ての値が `class_type`（文字列）を持つオブジェクトであること。ラッパ形式（`{"prompt": <グラフ>}`）ではその `prompt` が同じ条件を満たすこと。
- **UI 形式 `workflow`**：JSON オブジェクトで `nodes` と `links` がともに配列であり、`nodes` に**ノードらしい要素（`id` が非 null で `type` が文字列のオブジェクト）が最低 1 つ**含まれること。ラッパ形式（`{"workflow": <グラフ>}`）も可。空配列や非ノード要素だけの `nodes` は workflow とみなさない（D-36）。
- この構造判定は PNG テキストチャンク経路と JPEG COM 経路で共通である。

### 3.4 JSON の受理範囲

- JSON は `serde_json` と同じ境界で受理する（D-11・D-31・D-32）：bare `NaN` / `Infinity`、非有限数（`1e999` 等）、単独サロゲート、f64 で有限に収まらない整数、コンテナ 127 段を超える入れ子を拒否する。
- 先頭・末尾の strip は JSON の空白（space / tab / CR / LF）だけに限定する。Unicode 空白や `\x1c` 等は受け付けない。

### 3.5 JPEG COM（0xFE）

- JPEG COM 本文は次のいずれかの候補として振り分ける（D-30・D-33）：
  - NovelAI 設定 JSON：設定キー（`uc` / `sampler` / `scale` / `seed` / `steps` / `strength` / `noise` / `noise_schedule` / `sm` / `sm_dyn` / `n_samples` / `cfg_rescale`）を 2 個以上持つ JSON、または `Comment`（文字列）と `Description` を持つパック形式
  - ComfyUI の prompt / workflow JSON（§3.3 の構造判定）
  - SwarmUI の `sui_image_params` JSON
  - A1111 形式のテキスト
- 同じ COM 本文から該当する候補はすべて集め、上位候補の pair が成立しない場合でも下位候補を落とさない（D-36）。採否は §3.1 の優先順位で決まる。
- 汎用 JSON・壊れた JSON・JSON でない通常テキストは検出しない。
- **実物の JPEG COM に ComfyUI / SwarmUI の JSON が入っている画像は確認されていない（実物未確認）。** 合成フィクスチャのみで固定している（D-33）。

## 4. ComfyUI グラフの辿り（本ライブラリの主対象）

### 4.1 対象グラフと正規化（REQ-L7）

- 対象は 2 形式とし、内部では共通のグラフ表現（ノード／入力／リンク／出力スロット）へ正規化してから辿る：
  1. `prompt`（API 形式）：ノード辞書＋ `[node_id, slot]` リンク
  2. `workflow`（UI 形式）：ノード配列＋ links 配列。`widgets_values` は表が宣言したウィジェット名との位置対応を、宣言数と保存値数が一致するときだけ行う
- ラッパ形式（`{"prompt": <グラフ>, ...}`）の剥がしと、`workflow` キーに API 形式が紛れている場合の扱いも正規化で吸収する。
- EXIF UserComment 等の他担体から来た JSON も、レコード群の段階で ComfyUI 候補に振り分けられていれば同じ対象とする。

### 4.2 役割決定とテキスト解決器（REQ-L8）

- 辿りはテーブル駆動のテキスト解決器とする。ノード種別ごとの意味論（入力キー、出力スロットの役割、静的解決の可否）は**表データ**として持ち、コードに散らさない。
- 表が持つ役割カテゴリ：
  - アンカー（CONDITIONING の pos/neg 入力を持ち辿りの起点になるもの）
  - 役割固定のテキスト保持者（キー／スロット自体が pos/neg を表すもの）
  - 役割なしエンコーダ（text → CONDITIONING。役割は下流で決まる）
  - 純テキスト保持者（STRING を出すだけ）
  - 連結・変換（決定的に計算できるものだけ静的適用する）
  - 通過ノード（テキストを持たず、辿りを止めてはいけないもの）
  - 条件付けの結合・加工
  - Wildcard／動的プロンプト（静的に決まる範囲のみ）
  - 外部・実行時由来（`external` / `generated` として明示し、静的解決しない）
  - シンク／スケジュール等の終端（表に行を置かず、表に無いノードとして止める。D-8b）
- 表への追加・変更は、対象ノードの `class_type` を実コードの `NODE_CLASS_MAPPINGS` キーまたは実サンプルで裏取りしてから行う。表示名の転記は禁止（D-8）。各行の根拠は `verified` に `core:` / `real:` / `upstream:` / `frontend` の接頭辞で記録する。

### 4.3 アンカーと複数アンカー（REQ-L9）

- アンカーの定義は表で与える（KSampler / KSamplerAdvanced は含む。SamplerCustom 系は、公式 guider で入力キーが役割を明示するものだけを guider 経由のアンカーとして含める。カスタム guider は裏取りできたものを個別に表へ追加した場合のみ対象とする。D-7）。
- 複数アンカーがある場合（D-20）：
  - 全アンカーの解決結果が同一の pos/neg ペアに一致する場合はそれを採用する
  - 一致しない場合は `unextracted` とし、各アンカーの解決結果は `provenance` の `anchors` に残す（どれが本線かは決めない）

### 4.4 推測で役割を付けない（REQ-L10）

- スロットの並び順等からの役割推測はしない。解決できないテキストは `unconnected_texts` へ落とす。
- `inputs.text` 自体がリンク（他ノード参照）の場合は、その先を解決器で辿る。文字列リテラルでない・辿り先が静的解決不可の場合はその方向を未解決とする。
- 失敗した方向の試行で「消費」した印は巻き戻し、未接続テキストとして残す。

### 4.5 parameters フォールバック（REQ-L11）

- グラフの辿りで pos/neg が 1 件も取れない場合に限り、同梱の `parameters` を A1111 形式として解釈してよい。その場合 `provenance` に `comfyui.parameters_fallback` を明示する。
- グラフから取れた場合はフォールバックと併記しない。

### 4.6 解決器の規則（D 番号は `docs/decisions.md`）

- 複数テキストフィールドのエンコーダは、非空の本文が 1 つだけ、または全部同一のときだけ採用する。異なる本文が複数ある場合は未抽出とし、本文は `unconnected_texts` に残す（D-3）。
- テキストを出すノードが CONDITIONING の位置に繋がっている場合は、アンカーの入力キーが示す役割の本文として採る（D-4）。
- `clean_whitespace` 等の整形系ウィジェットは適用しない（D-5）。
- JPS の名前付き区切り（`comma` / `space` / `newline` / `none` 等）は対応表で解決し、表に無い名前は生の文字列を使う。明示された区切り（空文字列を含む）はそのまま採用し、未指定のときだけ既定値に落とす（D-6・D-34）。
- 条件付けの結合ノード（`ConditioningConcat` / `ImpactConcatConditionings` / `ConditioningCombine`）は、両入力が同じ役割に解決できる場合のみ、入力順に連結して採用する。役割の混在・未解決の入力があれば未抽出とする（D-15）。
- 結合ノードの入力が `text=""` のエンコーダへの直リンクなら空テキストとして連結し、全部空のときだけ未抽出とする（D-16）。
- `CR Combine Prompt` / `CR Text Concatenate` は全パーツの接続を要求し、空パーツも区切り込みで連結する。未接続パーツが 1 つでもあれば連結全体を未抽出とする（D-17）。
- `CR Text Concatenate` の UI 形式は `widgets_values` の配列を `text1` → `text2` → `separator` の宣言順として解釈する（D-19）。
- `populated_text` が存在して空文字列なら「空として確定した本文」、連結パーツが全部空なら確定した空文字列として扱う（D-12）。
- エンコーダ経路でも深さを引き継ぐ。深さの上限は 64（`depth > 64` で打ち切り）とし、65 段目まで解決できる。共有 DAG の解決は残り深さ（予算）ごとにメモ化する（D-34・D-36）。

## 5. 対象外

- 画像ファイルの解析（チャンク／EXIF／stealth 等）— メタデータ読み取り層と利用側の領分
- segment 化、repeat、LLM 採点 — 利用側の領分
- 生成パラメータ（seed／steps／cfg 等）の構造化 — 照合にも同一判定にも使わないため本ライブラリでは返さない。ただし辿りの過程で得た値は捨ててよく、保持は義務付けない

## 6. 実装の形（REQ-L12）

- 置き場は**独立リポジトリ**とし、共有フィクスチャ集も同じリポジトリに置く。
- 実装は言語ごと（Python と Rust）に持つが、**意味論の正本は本書＋フィクスチャ集**とし、コード同士を正本にしない。
- Python 実装は `src/prompt_extract/`、Rust 実装は `rust/`（クレート `prompt_extract`）にある。互いのコード共有はせず、フィクスチャ適合（§7）で意味論の一致を担保する。

## 7. フィクスチャと適合（REQ-L13）

- 共有フィクスチャ集はこのリポジトリに置き、形式は **JSON 1 件 1 ファイル**とする。ファイル名をケース ID とする。1 件の構成：
  - 入力：レコード群（`source`／`keyword`／`body`）。ComfyUI の件はグラフ JSON を含む
  - 期待値：§1.3 の出力構造そのもの（`source`／`pos`／`neg`／`status`／`provenance`／`unconnected_texts`／`semantics_version`）
- 各言語の実装は同じフィクスチャ集を全部通すことを適合条件とする。1 件でも不一致があれば、その実装はその版の意味論に適合していない。
- フィクスチャは実サンプルに基づくもの、実サンプルを縮約したもの、実サンプルの無いケースを合成で固定したものを含む。実サンプルの無いケース（JPEG COM 内の ComfyUI / SwarmUI JSON 等）は、合成フィクスチャであることを各フィクスチャの `note` に明記する。
- フィクスチャは `tools/fixture_manifest.json` の `inline_records` から `tools/build_fixtures.py` で再生成できる。

## 8. 意味論の版（REQ-L14）

- 抽出意味論には版（`semantics_version`）を付け、抽出結果が変わる変更では必ず版を上げる。
  - 理由：ComfyUI 辿りの拡張や JSON 境界の変更で、従来 `unextracted` だったレコードが抽出済みに変わることがある。保存済みの結果と照合する利用側が「版の違いによる差」と「バグによる差」を区別できる必要がある。
- `semantics_version` は `src/prompt_extract/version.py`、`rust/src/version.rs`、全フィクスチャの `expected.semantics_version` で同じ値にする（現在 `0.2.6`）。
- 配布物の版（`pyproject.toml`・`__version__`・`rust/Cargo.toml`・`rust/Cargo.lock`）は semantics_version とは別系統だが、同じ値に揃える（現在 `0.2.6`）。
- 既存の保存結果との比較が必要な場合は、実データで移行前後の差を計測してから切り替える（`tools/measure_section8.py`）。

## 9. 参照

- 実装上の判断：`docs/decisions.md`
- 検証方法と結果：`docs/verification.md`
- ノード意味論の表：`src/prompt_extract/table.py`・`rust/src/table.rs`（各行の `verified` に根拠）
