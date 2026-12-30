# 共通 pos/neg 抽出ライブラリ 仕様書 v0.1

## 0. 本書の位置づけ

- 目的：生成元ごとの positive / negative 抽出（特に ComfyUI グラフの辿り）を、利用側ごとに実装する現状をやめ、**意味論を1か所で定義し、各言語の実装が同じフィクスチャで適合する**形にする。
- 起点（2026-12-07 ユーザー決定）：sdstorytriage で pos/neg 判別を独自に持つより、ライブラリ化して aiMetaViewer に搭載済みの positive/negative 判定を持ってくる形にする。進め方は「まず共通ライブラリの仕様だけを別に切る」が先で、triage 仕様 §3 の書き換えは後段の作業とする。
- 本書は仕様のみを定める。実装・リポジトリ作成は本書の範囲外（§9 の未決は 2026-12-07 に全件決定済み。着手前提は Phase 0 の実サンプル棚卸し）。

## 1. 利用側と前提

### 1.1 利用側（想定）

| 利用側 | 言語 | 入力の形 | 本ライブラリへの期待 |
|---|---|---|---|
| sdGalleryImporter | Rust | fast_meta のレコード群 | §6 抽出規則の実装の正本を本ライブラリへ移す |
| sdstorytriage | Python | importer が出した txt サイドカー | txt から復元したレコード群に対して同じ抽出を行い、importer DB の prompt_hash と一致させる |
| ストーリー生成フロントエンド | Python | importer DB / txt | triage と同じ Python 実装を再利用する |
| aiMetaViewer | JavaScript | 画像メタデータ（ブラウザ内） | コード共有はしない。フィクスチャ適合（§7）で意味論の一致を担保する。表示ポリシーは移さない（§2.3）。関係は双方向で、本ライブラリ側で進化したロジックを aiMetaViewer が後から取り込むこともある（2026-12-07 ユーザー明言） |

### 1.2 層の位置（REQ-L1）

- 本ライブラリは fast_meta の**上位の解釈層**とする。fast_meta の中には入れない。
  - fast_meta の責務は構造抽出まで（レコードの切り出し）。pos/neg への分解・生成元の判定は fast_meta の機能ではない（importer 仕様 REQ-6.4 の現行定義と同じ線引き）。
  - 理由：fast_meta は「メタデータが無い大多数の画像で重い仕事をしない」負ケース原則で設計されており、グラフ解釈のような解釈コストを下層へ入れない。
- 入力は「レコード群」（keyword と本文の組、および由来 Source）に統一する。画像ファイルの読み取り・チャンク解析は本ライブラリの責務外（fast_meta／利用側の仕事）。
  - triage のように txt から読む利用側は、txt → レコード群の復元を利用側で行い、本ライブラリにはレコード群で渡す。

### 1.3 出力（REQ-L2）

抽出結果は次の構造で返す（言語ごとの型は実装側で対応させる）：

- `source`：判定した生成元（`novelai` / `comfyui` / `a1111` / `swarmui` / `invokeai` / `unknown` / `none` / `error` の別は importer §6.1 の決定規則に従う）
- `pos` / `neg`：文字列。取れない場合は「未抽出」を状態で表し、空文字列と混同しない
- `status`：`extracted`（pos が取れた）／`unextracted`（pos が取れない）。neg が無い場合は pos が取れていれば `extracted` とし、neg は空文字列（importer REQ-6.3）
- `provenance`：どの候補・どの経路で取れたかを表す dict。`kind`（例：`comfyui.prompt` / `comfyui.workflow` / `comfyui.parameters_fallback` / `novelai.comment_uc`）を常に持ち、未抽出の理由は `reason`、複数アンカーがあるときはアンカーごとの解決結果を `anchors` に入れる（U-L9）。利用側がログ・表示で由来を出すために必須とする
- `unconnected_texts`：役割（pos/neg）を決められなかったテキストノードの本文一覧。役割を推測で埋めた結果は返さない（§4.4）
- `semantics_version`：抽出意味論の版（§8）。結果と一緒に必ず返す

## 2. 共通原則

### 2.1 正規化をしない（REQ-L3）

- pos/neg の文字列は原文のまま返す。空白・タグ順・表記の正規化は一切しない（importer REQ-7.2 と同じ前提。prompt_hash の完全一致照合が成り立つ条件）。
- prompt_hash の定義は importer REQ-4.1 と同一（`SHA-256(pos || "\x00" || negative)`、UTF-8、小文字16進）で、本ライブラリは変更しない。

### 2.2 失敗で全体を止めない（REQ-L4）

- 1件の抽出失敗（壊れた JSON、辿りの不成立等）はその件を `unextracted` として返し、例外で呼び出し側の処理全体を止めない。

### 2.3 表示ポリシーを持たない（REQ-L5）

- aiMetaViewer から移すのは**辿りのロジックだけ**とする。viewer 固有の判断（生成シグナル／workflow シグナルによる表示可否、Unconnected Prompt Nodes の見せ方等）は本ライブラリに入れない。
- 「テキストプロンプトが存在しないワークフロー」（例：画像条件付けのみの復元系）は、ライブラリ側では `unextracted` ＋理由として返し、それを表示対象にするかは利用側が決める。

## 3. フラット形式の抽出（REQ-L6）

- NovelAI / A1111 / SwarmUI / InvokeAI の抽出元・優先順位・部分抽出の扱いは、**importer 仕様 §6.1〜§6.3 および §6.7 を規範としてそのまま採用する**。本書で二重に定義しない。
  - NovelAI：`Description` 本文＝pos、`Comment` JSON の `uc`＝neg、判定条件は §6.1 の固定条件に従う
  - A1111：`parameters` の分割は §6.2 の規則どおり
  - 複数候補の優先順位は §6.1 の順（NovelAI → ComfyUI → A1111 → SwarmUI → InvokeAI）
- これらは差が小さい形式であり、本ライブラリ化の主対象ではない。ただし実装は利用側ごとに複製せず、本ライブラリの1実装を使う（ドリフト防止は ComfyUI 以外にも効くため）。

## 4. ComfyUI グラフの辿り（本ライブラリの主対象）

現行 importer REQ-6.4 は「API 形式 `prompt` のみ・直接リンクのみ・KSampler 系のみ・複数サンプラーは未抽出」という最小形で、これは本章で置き換える（移行の扱いは §8）。

### 4.1 対象グラフと正規化（REQ-L7）

- 対象は2形式とし、内部では共通のグラフ表現（ノード／入力／リンク／出力スロット）へ正規化してから辿る：
  1. `prompt`（API 形式）：ノード辞書＋ `[node_id, slot]` リンク
  2. `workflow`（UI 形式）：ノード配列＋ links 配列。**importer 現行は対象外だが、triage の対象には workflow 直乗り（prompt を持たず workflow のみ）の画像があるため、本ライブラリでは対象に含める**
- ラッパ形式（`{"prompt": <グラフ>, ...}`）の剥がしは importer REQ-6.4 の現行規則を継承する。
- EXIF UserComment 等の他担体から来た JSON も、レコード群の段階で ComfyUI 候補に振り分けられていれば同じ対象とする（振り分け規則は importer §6.7）。

### 4.2 役割決定とテキスト解決器（REQ-L8）

- 辿りはテーブル駆動のテキスト解決器とする。ノード種別ごとの意味論（入力キー、出力スロットの役割、静的解決の可否）は**表データ**として持ち、コードに散らさない。
- 表の初期内容は aiMetaViewer 側の調査資料「ComfyUI テキスト解決器カタログ」（comfyui-text-node-catalog.md）の役割別分類を正とする：
  - アンカー（CONDITIONING の pos/neg 入力を持ち辿りの起点になるもの）
  - 役割固定のテキスト保持者（キー／スロット自体が pos/neg を表すもの）
  - 役割なしエンコーダ（text → CONDITIONING。役割は下流で決まる）
  - 純テキスト保持者（STRING を出すだけ）
  - 連結・変換（決定的に計算できるものだけ静的適用する）
  - 通過ノード（テキストを持たず、辿りを止めてはいけないもの）
  - 条件付けの結合・加工
  - Wildcard／動的プロンプト（静的に決まる範囲のみ）
  - 外部・実行時由来（`external` / `generated` として明示し、静的解決しない）
  - シンク／スケジュール等の終端の扱い
- 表への追加・変更は、対象ノードの `class_type` を実コードの `NODE_CLASS_MAPPINGS` キーまたは実プロンプトで裏取りしてから行う（カタログ §0.2 の運用ルール。表示名の転記は禁止）。

### 4.3 アンカーと複数アンカー（REQ-L9）

- アンカーの定義は表で与える（KSampler / KSamplerAdvanced は含む。SamplerCustom 系は、公式 guider で入力キーが役割を明示するものだけを guider 経由のアンカーとして含める。カスタム guider は裏取りできたものを個別に表へ追加した場合のみ対象とする。2026-12-07 決定、旧 U-L4）。
- 複数アンカーがある場合の現行 importer 規則は「一律に未抽出」。本ライブラリでは次を採用する（2026-12-07 決定、旧 U-L2）：
  - 全アンカーの解決結果が同一の pos/neg ペアに一致する場合はそれを採用する
  - 一致しない場合は `unextracted` とし、各アンカーの解決結果は `provenance` 側の詳細として残す（どれが本線かは決めない）

### 4.4 推測で役割を付けない（REQ-L10）

- スロットの並び順等からの役割推測はしない。解決できないテキストは `unconnected_texts` へ落とす（aiMetaViewer 側の暫定修正で確立した規則）。
- `inputs.text` 自体がリンク（他ノード参照）の場合は、その先を解決器で辿る。文字列リテラルでない・辿り先が静的解決不可の場合はその方向を未解決とする。

### 4.5 parameters フォールバック（REQ-L11）

- グラフの辿りで pos/neg が1件も取れない場合に限り、同梱の `parameters` を A1111 形式として解釈してよい。その場合 `provenance` に `parameters_fallback` を明示する（カタログ §5 の既決事項）。
- グラフから取れた場合はフォールバックと併記しない。

## 5. 対象外

- 画像ファイルの解析（チャンク／EXIF／stealth 等）— fast_meta と利用側の領分
- segment 化、repeat、LLM 採点 — 利用側（importer／triage）の領分
- 生成パラメータ（seed／steps／cfg 等）の構造化 — importer REQ-6.6 と同じく、照合にも同一判定にも使わないため本ライブラリでは返さない。ただし辿りの過程で得た値は捨ててよく、保持は義務付けない

## 6. 実装の形（REQ-L12）

- 置き場は**独立リポジトリ**とする（2026-12-07 決定、旧 U-L1）。fast_meta リポジトリ内には置かない。共有フィクスチャ集も同じ独立リポジトリに置く。リポジトリ名は作成時に決める。
- 実装は言語ごと（当面 Python と Rust）に持つが、**意味論の正本は本書＋フィクスチャ集**とし、コード同士を正本にしない。
- Python 実装が最初の実装対象（triage／フロントエンドが最初の利用側）。Rust 実装は importer 移行の段階で作る（§10）。
- aiMetaViewer の JavaScript 実装は既存のものを維持し、移植・置き換えはしない。§7 の適合で足並みを揃える。

## 7. フィクスチャと適合（REQ-L13）

- 共有フィクスチャ集は独立リポジトリ（U-L1）に置き、形式は **JSON 1件1ファイル**とする（2026-12-07 決定、旧 U-L5）。ファイル名をケース ID とする。1件の構成：
  - 入力：レコード群（keyword／Source／本文）。ComfyUI の件はグラフ JSON を含む
  - 期待値：§1.3 の出力構造そのもの（source／pos／neg／status／provenance）
- 各言語の実装は同じフィクスチャ集を全部通すことを適合条件とする。1件でも不一致があれば、その実装はその版の意味論に適合していない。
- フィクスチャは実サンプルから作る。推測で作った合成グラフだけで固めない（実サンプル棚卸しが前提。triage 仕様 Phase 0 の在庫取りと共通化できる）。
- aiMetaViewer の既存回帰フィクスチャ（縮約グラフ等）は、形式を本節に合わせて取り込む。

## 8. 意味論の版と移行（REQ-L14）

- 抽出意味論には版（`semantics_version`）を付け、抽出結果が変わる変更では必ず版を上げる。
  - 理由：本ライブラリの ComfyUI 辿りは現行 importer REQ-6.4 より広いため、移行すると従来 `unextracted` だったページが抽出済みに変わり、prompt_hash・segment が変わる。importer DB と照合する利用側（triage の Phase 0 照合）が「版の違いによる差」と「バグによる差」を区別できる必要がある。
- importer の移行時は、移行前後で抽出結果が変わるページ数を実サンプルで測ってから切り替える。再取り込みの要否はその実測を見て利用側（importer 仕様側）で判断する。

## 9. 未決事項

- **U-L1（決定済み 2026-12-07）**：独立リポジトリに置く。フィクスチャ集も同リポジトリに置く。リポジトリ名は作成時に決める
- **U-L2（決定済み 2026-12-07）**：§4.3 の提案を採用する。全アンカーが同一の pos/neg ペアに一致すれば採用し、一致しなければ未抽出とする
- **U-L3（決定済み 2026-12-07）**：workflow 形式のみの画像は importer DB 側でも抽出対象に広げる。ただし段階移行とし、Phase 1 は triage（Python）先行、DB 側は Phase 2 の Rust 移行時に §8 の実測を経て切り替える。先行期間の抽出差は `semantics_version` の違いとして区別する
- **U-L4（決定済み 2026-12-07）**：SamplerCustom 系は公式 guider で入力キーが役割を明示するものだけを含める（CFGGuider 系、BasicGuider は conditioning 1本＝pos）。カスタム guider は裏取りできたものを個別に表へ追加した場合のみ
- **U-L5（決定済み 2026-12-07）**：フィクスチャ集は JSON 1件1ファイルとし、ファイル名をケース ID とする

§9 の未決は 2026-12-07 に全件決定済み。残る着手前提は Phase 0 の実サンプル棚卸しのみ。

### Phase 1 完了後の決定（2026-12-07、実装側 decisions.md の未解決事項への回答）

- **U-L6**：条件付けの結合・加工ノード（`ConditioningConcat`／`ImpactConcatConditionings`／`ConditioningCombine`）は、両入力が同じ役割（pos 同士／neg 同士）に解決できる場合のみ、その役割で採用する。テキストは入力順に連結する。役割の混在や未解決の入力がある場合は未抽出とする（U-L2 の一致原則の延長）
- **U-L7**：複数フィールドエンコーダ（`text_g`／`text_l` 等）は、非空の本文が1つだけ、または全部同一のときだけ採用する。異なる本文が複数ある場合は未抽出とし、本文は `unconnected_texts` に残す。連結による合成規則は置かない
- **U-L8**：InvokeAI 旧 `sd-metadata` 形式は今回対象外とする。importer 仕様側でキー構成が確定したら追随する旨を明記する（現状は生成元判定のみ）
- **U-L9**：出力の `provenance` は dict（`kind`／`reason`／`anchors` を持つ構造体）を正として確定する。§1.3 の例も dict 形に書き換える
- **U-L10（決定済み 2026-12-08）**：U-L6 の連結ノードで、片方の入力が `text=""` の CLIPTextEncode の場合は、空テキストとして連結する（もう一方をそのまま採用）。両方の入力が空のときだけ未抽出とする。空エンコーダは "" に解決できるのであり、未解決入力とは扱わない
- **U-L11（決定済み 2026-12-08）**：CR Combine Prompt／CR Text Concatenate のパーツのうち、空パーツは空テキストとして連結し、区切りはソースの挙動どおり常に入れる。未接続パーツがある場合だけ、その連結全体を未抽出とする
- **U-L12（決定済み 2026-12-08）**：CR Text Concatenate で連結順が宣言されていないケースは、保存データの `widgets_values` の配列順を連結順として採用する。実装時に実サンプルで順序が ComfyUI の読み込み順と一致することを確認する
- **U-L13（再確認 2026-12-08）**：複数アンカー不一致のケースは U-L2 を維持し、未抽出のままにする。アンカーへの優先順位付けは行わない
- **U-L14（再確認 2026-12-08）**：旧 InvokeAI の `sd-metadata` は U-L8 を維持し、対象外のまま importer 側のキー構造の確定を待つ
- **U-L15（決定済み 2026-12-10）**：DPRandomGenerator（comfyui-dynamicprompts）は対応ノードとして追加せず、未抽出のままにする。理由：メタデータに残るのは生成文ではなくテンプレートであり、`save_to_metadata` が未設定の実サンプルでは生成文が残らない。テンプレートを pos として抽出すると prompt_hash が実際の生成文を指さなくなる
- **U-L17（決定済み 2026-12-10）**：空白の扱いは、ライブラリは原文保持で確定する（prompt_hash の正規化なし定義と整合）。aiMetaViewer の空白正規化は表示層の差として分離し、抽出結果の同一性判定には使わない
- **U-L16（決定済み 2026-12-10）**：aiMetaViewer への規則の取り込みは部分的取り込みとする。aiMetaViewer は Web 拡張であり軽量化が前提のため、規則ごとに負ケース（大半の画像）の処理コストで判定し、重い処理になる規則は見切って取り込まない。全件一括の取り込み／不採用はしない。実施は aiMetaViewer 側の作業として切り分ける
- **U-L18（決定済み 2026-12-10）**：未接続テキストの扱いは aiMetaViewer 側もライブラリに揃え、positive に列挙せず分離する。実施は aiMetaViewer 側の作業として切り分ける
- **U-L19（決定済み 2026-12-10）**：フラット形式（NovelAI／A1111／SwarmUI／InvokeAI）の pos/neg 意味論は、importer §6／ライブラリと aiMetaViewer 自身のパーサで二重実装のまま受け入れて閉じる。正は importer §6／ライブラリ側とし、食い違いが見つかった場合はライブラリ側へ寄せて重複を解消する。新たな適合確認作業は起こさない
- **U-L20（決定済み 2026-12-10）**：U-L16 の部分的取り込みの内訳として、U-L6／U-L10／U-L11 は aiMetaViewer への取り込み対象に確定する（該当ノードがある workflow でのみ効き、負ケースのコストがほぼゼロのため）。§4.3 とフォールバックは aiMetaViewer 側で個別に判定する。実施はいずれも aiMetaViewer 側の作業として切り分ける

### JPEG COM 内 JSON の抽出拡張（2026-12-28 決定）

- JPEG COM（0xFE）の本文は、NovelAI 設定 JSON（PNG の `Comment` と同じ `prompt`／`uc`）に加えて、ComfyUI の prompt JSON（全ノードに `class_type` を持つ API 形式）・workflow JSON（`nodes` と `links` が配列の UI 形式）・SwarmUI の `sui_image_params` JSON も候補にする。判定は PNG テキストチャンク側の構造判定を流用し、汎用 JSON は検出しない。実物の JPEG COM に ComfyUI／SwarmUI JSON がある画像は確認されていない（実物なし、根拠は decisions.md D-33）
- 連結ノードの区切りは、明示された値（空文字列を含む）をそのまま採用する。未指定（入力キーが無い）のときだけ既定値に落とす
- 共有 DAG の評価はメモ化する（深さ上限による切り捨ての意味論は変えない）。EncoderPorts 経路でも深さを引き継ぐ（D-34）

## 10. フェーズ

- **Phase 0**：実サンプル棚卸しとフィクスチャ集の初版（生成元ごとに実物最低1件、ComfyUI は prompt 形式・workflow 形式・parameters フォールバック・複数アンカー・未接続テキストの各ケースを含む）。Muse 側既存資産の棚卸し結果は `prompt-extract-library-phase0-inventory.md`（ComfyUI 中核ケースは着手可、フラット形式実物・txt サイドカー実物・guider 実物は不足）
- **Phase 1**：Python 実装＋フィクスチャ適合。triage が最初の利用側（この時点で triage 仕様 §3 を本書参照へ書き換える）
- **Phase 2**：Rust 実装＋ importer の §6 実装を本ライブラリへ移行（§8 の実測を先に行う）。workflow 形式のみの画像の DB 側抽出もこの段階で有効化する（U-L3 決定）
- **Phase 3**：aiMetaViewer（JavaScript）のフィクスチャ適合確認。本ライブラリ側で進化したロジックの aiMetaViewer への取り込みもここで扱う。以後の意味論変更はフィクスチャ先行で3実装へ伝播させる

## 11. 参照

- sdGalleryImporter 仕様書 §6（`~/workspace/sdGalleryImporter-plan-design-spec-requirements.md`）
- sdstorytriage スクリプト仕様書 §3・§14（`story-triage-script-spec.md`）
- ComfyUI テキスト解決器カタログ（`~/workspace/goals/ai-meta-viewer-speedup-and-lightness-refactoring/files/comfyui-text-node-catalog.md`）
- aiMetaViewer 検知ミス修正仕様書 §8（グラフ解釈、`ai-meta-viewer-detection-fix-spec.md`）
