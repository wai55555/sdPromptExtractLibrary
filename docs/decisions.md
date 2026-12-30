# 実装上の判断（decisions）

- 対象：`docs/prompt-extract-library-spec.md`
- semantics_version：**0.2.6**
- 配布物の版：**0.2.6**（`pyproject.toml`・`__version__`・`rust/Cargo.toml`・`rust/Cargo.lock`）

仕様が決めていない点、または仕様の記述だけでは実装が一意に決まらない点について、採用した判断と理由を残す。D 番号はコード・フィクスチャ・テストから参照される。

## D-1. 出力の `provenance` は構造体（dict）にする

`provenance` は `{"kind": "...", ...}` の dict にした。

- 常に `kind` を持つ（`comfyui.prompt` / `comfyui.workflow` / `comfyui.parameters_fallback` /
  `novelai.comment_uc` / `novelai.comment_prompt` / `a1111.parameters` /
  `swarmui.sui_image_params` / `invokeai.invokeai_metadata` / `unknown.description` /
  `unknown` / `none` / `error`）。
- 未抽出の理由は `reason`（`no_anchor` / `no_text` / `anchor_mismatch` / `no_pos` /
  `read_error` / `unparsable`）に入れる。
- 複数アンカーがあるときは `anchors`（アンカーごとの `node` / `class_type` / `pos` / `neg`）を
  入れる。一致した場合も入れ、どれが本線かは決めない。

## D-2. `pos` が `None` のときだけ未抽出

未抽出は `pos = null` / `neg = null` / `status = "unextracted"` で表す。抽出済みで neg が
無い場合は `neg = ""`。

空文字列リテラルのテキストノード（`text: ""`）は「プロンプトが無い」として未抽出側に倒す。
空のプロンプトを pos として採用すると `prompt_hash` が「空文字列のプロンプト」と衝突するため。

## D-3. 複数テキストフィールドのエンコーダは、同一本文のときだけ採用

`CLIPTextEncodeSDXL`（`text_g`/`text_l`）、`CLIPTextEncodeFlux`（`clip_l`/`t5xxl`）、
`CLIPTextEncodeSD3` などは 1 ノードが複数の本文を持つ。

- 非空の本文が 1 つだけ → それを採用。
- 複数あるが全て同一 → それを採用。
- 異なる本文が複数 → **決めない**（未抽出）。本文は `unconnected_texts` に残す。

異なる本文を `\n` で連結する案は採らなかった。連結順序や区切りが仕様に無く、保存済みの
`prompt_hash` と比較できない値を作ってしまうため。

## D-4. テキストを出すノードが CONDITIONING の位置に繋がっている場合は本文を採る

アンカーの `positive`/`negative` 入力（役割がキーで明示されている）に、
`PrimitiveString` や `Text Concatenate` のような STRING ノードが直接繋がっているグラフがある。
型としては CONDITIONING ではないが、役割はアンカー側で決まっており、本文も明示されている
ため、その本文をその役割のテキストとして採る。

逆方向（`Efficient Loader` の `positive` に `CLIPTextEncode` が繋がる形）も同じ判断で許容する。
どちらも「役割は明示・本文は明示」であり、推測ではない。

## D-5. `clean_whitespace` などの整形系ウィジェットは適用しない

WAS の `Text Concatenate` には `clean_whitespace` があるが、REQ-L3（正規化をしない）に従い
適用しない。連結の区切りだけを `delimiter` から取る。

## D-6. JPS の名前付き区切り

`Text Concatenate (JPS)` の `delimiter` は `comma` / `space` / `newline` / `none` などの
名前で保存される。`comma` → `", "`、`space` → `" "`、`newline` → `"\n"`、`none` → `""`
（`new line` も `"\n"`）の対応を採る。名前が表に無い場合は生の文字列をそのまま区切りとして
使う。

## D-7. `Efficient Loader` / `easy fullLoader` は「役割付きテキスト入力＋役割付き出力」

- `Efficient Loader` は `positive`/`negative` というテキスト入力を持ち、出力スロット 1/2 が
  CONDITIONING の pos/neg である。`KSampler (Efficient)` は同じノードの 1/2 出力を下流
  アンカーへ中継する。この 2 つは `ENCODER_PORTS` / `ANCHOR`（出力スロット付き）として表に持つ。
- `easy fullLoader` は実サンプルが無いため、先行実装の表（出力スロット 4/5）を根拠に同じ
  扱いにした（表の `verified` に `upstream:` と明記）。
- SamplerCustom 系は公式 guider（`CFGGuider`・`BasicGuider`・`DualCFGGuider`）の入力を
  役割の根拠にする。`BasicGuider` は conditioning 1 本＝pos。カスタム guider は裏取りできた
  ものを個別に追加した場合のみ対象とする。

## D-8. 未裏取りのノードは表に入れない

実サンプルで `class_type` と役割を確認できていないものは表に入れない。表に無いノードは
辿りを止め、未抽出として返す（REQ-L10）。追加は「実コードの `NODE_CLASS_MAPPINGS` か
実サンプルでの裏取り」が取れてから行う（§4.2）。

## D-8b. シンク／スケジュール等の終端は表に行を置かない

`SaveImage` / `PreviewImage` / `BasicScheduler` / `KSamplerSelect` / `RandomNoise` などの行を
**置かない**ことで表現する。これらは CONDITIONING の経路に現れずテキストも出さないため、
表に無いノード＝辿らない（未解決）で正しく止まる。行を足すのは「終端なのに辿りを止めては
いけない」実例が出たときに限る。

## D-8c. 実サンプルで裏取りして表に追加したノード

| `class_type` | 追加した意味論 | 根拠 |
|---|---|---|
| `KSampler //Inspire` | アンカー（`positive`／`negative`） | 実サンプルで入力キーが同一 |
| `CR Combine Prompt` | 連結（`part1`〜`part4`、区切りは `separator`） | 実サンプルで全件同形。part は `DF_Text_Box` の `Text` に接続 |
| `CR Text Concatenate` | 連結（`text1`／`text2`、区切りは `separator`） | 実サンプルで同形 |
| `WeiLinComfyUIPromptAllInOneNeg` | 純テキスト保持者（`negative`） | 実サンプルで同形。役割は消費側（`Efficient Loader.negative`）が決める |

その他のノードの根拠も表の `verified` に記録している（`core:` は ComfyUI 本体ソース、
`real:` は実サンプル、`upstream:` は先行実装の表、`frontend` は frontend ノード）。

## D-9. `source` は「pos を採った生成元」、採れなければ「判定できた最上位」

- pos を採った候補の生成元を `source` にする。
- どの候補からも pos が取れない場合は、判定できた生成元のうち優先順位が最上位のものを
  `source` にする。
- レコードが 1 件も無い → `none`。読み取り失敗（呼び出し側が `read_error=True` を渡す）→
  `error`。判定できた生成元が無い → `unknown`。
- `parameters` が JSON（SwarmUI 形式）のときは A1111 として解釈しない。このため
  `parameters` が SwarmUI JSON の構造パラメータは `source=swarmui` になる。

## D-10. JSON でない `prompt` キーでも comfyui と判定する

`prompt` キーがあれば comfyui と判定する（生成元の判定は本文の解析成否と独立）。壊れた JSON は
辿らず未抽出とする（`reason=unparsable`）。`workflow` キーも非 JSON なら同じ扱いとするが、
JSON が workflow の構造（§3.3）を満たさない場合は判定に使わない（D-36）。

## D-11. 非標準 JSON 定数（NaN / Infinity）は拒否する

ComfyUI の API 形式 `prompt` には、ウィジェットの評価結果が NaN のとき Python の
`json.dumps` が書き出す bare `NaN` が現れる。serde_json で解析する実装（Rust）はこれを含む
本文を「JSON として解析できない」扱いにする。Python 実装も `parse_constant` で拒否し、
同じ境界に合わせた。結果は `unextracted`（`reason=unparsable`）で、`parameters` があれば
REQ-L11 のフォールバックが発火する。

## D-12. 空の `populated_text` と「全部空の連結」は確定した空文字列

- `ImpactWildcardProcessor` などで `populated_text` が存在して空文字列なら、「空として
  符号化された」という確定した事実なので `""` を返す（未解決にしない）。
- 連結ノードのパーツがすべて空文字列だった場合も `""` を返す（未解決にしない）。パーツ自体が
  未解決（表に無いノード等）のときは、従来どおり連結結果を決めない。

## D-13. `provenance.reason` に `unparsable` を追加

`prompt`／`workflow` キーはあるが JSON として読めない場合、`kind` はその候補種別
（`comfyui.prompt` / `comfyui.workflow`）、`reason` は `unparsable` とする。
`no_text`（読めたが本文が取れない）と区別するため。

## D-14. semantics_version の規則

抽出結果が変わる変更では必ず `semantics_version` を上げる。版の値は
`src/prompt_extract/version.py`・`rust/src/version.rs`・全フィクスチャの
`expected.semantics_version` で同じにする。配布物の版（`pyproject.toml`・`__version__`・
`rust/Cargo.toml`・`rust/Cargo.lock`）は別系統だが、リリース時に同じ値へ揃える。

## D-15. 結合ノードの採用規則

`ConditioningConcat` / `ImpactConcatConditionings` / `ConditioningCombine` は、
**入力ごとに同じ役割で解決を試し、全部解決できたときだけ**その役割の本文として入力順に
連結する（区切り文字は入れない）。

- 入力順: `ConditioningConcat` は `conditioning_to` → `conditioning_from`、
  `ConditioningCombine` は `conditioning_1` → `conditioning_2`、
  `ImpactConcatConditionings` は `conditioning1..N` の**番号順**（文字列順ではない）。
- `ConditioningConcat` / `ConditioningCombine` は入力が両方そろっていることを要求する。
  `ImpactConcatConditionings` は存在する入力を全部要求する。
- 役割の混在は「相手側の役割でしか解決できない入力」として自然に失敗する。
- 未解決の入力が 1 つでもあれば未抽出。失敗した方向の試行で「消費」した印は巻き戻し、
  本文は `unconnected_texts` に残す。
- `ConditioningAverage` / `ConditioningMultiply` は対象外なので、従来どおり役割を決めない。

## D-16. 連結内の空エンコーダ

- D-15 の結合ノードの各入力について、通常の役割解決が `None` になったとき、その入力が
  **`text=""` のエンコーダへの直リンク**なら `""` として連結する（空エンコーダは `""` に
  解決できる。未解決入力とは扱わない）。
- 連結結果が空文字列（＝全部の入力が空）のときだけ未抽出（`reason=no_text`）。片方だけ空なら、
  もう一方の本文がそのまま採用される。
- アンカー直結の空エンコーダは D-2 のまま未抽出。リレー越しの空エンコーダは対象外（直リンクのみ）。

## D-17. CR 連結ノードの空パーツ・未接続パーツ

- `CR Combine Prompt` / `CR Text Concatenate` は「全パーツが接続されていること」を要求する
  （`strict_parts`）。未接続のパーツが 1 つでもあれば、その連結全体を未抽出にする。
- 接続されているパーツは、空文字列でも区切りを挟んで連結に含める
  （`part1 + separator + part2 + ...` と同じ）。たとえば `a, "", c, d` に `separator=","` なら
  `"a,,c,d"`。
- 他の連結ノード（JPS・StringConcatenate 等）は従来どおり空パーツを飛ばす。

## D-19. CR Text Concatenate のウィジェット順

- `CR Text Concatenate` のウィジェット順を表に宣言した
  （`widgets = ("text1", "text2", "separator")`。Comfyroll の `INPUT_TYPES` の宣言順と同じ）。
  UI 形式で `widgets_values` の配列が宣言順と同数なら、配列順をそのまま
  `text1` → `text2` → `separator` に対応づける。
- API 形式（`text1`／`text2` が入力キー）は従来どおりキー名で解決する。
- `text1`／`text2` をウィジェットとして保存した実物は確認されていないため、この順序は
  合成フィクスチャ `comfyui-workflow-cr-text-concat-widget-order` で固定している。

## D-20. 複数アンカー不一致

複数アンカーが同一の pos/neg ペアに解決できない場合は未抽出（§4.3）とし、アンカーへの
優先順位付けは行わない。フィクスチャ `comfyui-prompt-multi-anchor-mismatch` /
`comfyui-prompt-multi-anchor-unresolved` がこの規則を固定する。

## D-21. 旧 InvokeAI `sd-metadata` は対象外

旧 `sd-metadata` は対象外とし、キー構造が確定したら追随する。現状は生成元としても判定しない
（他に候補が無ければ `source=unknown`）。

## D-23. DPRandomGenerator は対応ノードにしない

DPRandomGenerator（comfyui-dynamicprompts）は対応ノードとして追加せず、未抽出のままにする。
メタデータに残るのは生成文ではなくテンプレートであり、`save_to_metadata` が未設定の実サンプル
では生成文が残らない。テンプレートを pos として抽出すると `prompt_hash` が実際の生成文を
指さなくなるため。上流の `String Literal (Image Saver)` も未対応。

## D-24. 空白は原文保持

ライブラリは pos/neg を**原文のまま**返し、空白の正規化（trim・改行除去・複数空白の圧縮など）を
行わない。`flat` の JSON 判定前の strip と `graph.normalize` の JSON 検出前の strip だけは
行うが、どちらも抽出する pos/neg の文字列には影響しない。A1111 の分割は行分割の定義
（末尾 `\r` の除去・末尾空行の除去・末尾 `Steps:` 行の除去）と、`Negative prompt:` ラベル
直後の空白 1 個の除去だけを行う。

## D-30. JPEG COM の NovelAI 設定 JSON 対応

JPEG の COM（0xFE）本文が NovelAI 設定 JSON のときに、PNG の `Comment` JSON と同じ扱いで
pos/neg を抽出する（`flat.collect` の `JpegComment` 経路）。

- 判定条件は次の構造確認に揃えた：
  - 設定キー（`uc` / `sampler` / `scale` / `seed` / `steps` / `strength` / `noise` /
    `noise_schedule` / `sm` / `sm_dyn` / `n_samples` / `cfg_rescale`）を 2 個以上持つ、または
  - `Comment`（文字列）と `Description` を持つパック形式。
- 抽出は既存の NovelAI JSON 解析（`novelai_pair`）を再利用する。pos は `prompt`
  （パック形式では `Description`）、neg は `uc`。`provenance.kind` は既存の
  `novelai.comment_uc` / `novelai.comment_prompt` をそのまま使う。
- 実物の JPEG COM にある NovelAI 設定 JSON のサンプルで pos/neg を抽出できたことを確認済み
  （ファイルの移動・変更はしていない）。

## D-31. JSON 境界とパック形式の修正

- **深いネストの JSON で RecursionError が漏れる**：`flat.parse_json_object` と
  `graph.normalize` で `RecursionError` も捕捉し、None（解析できない）として扱う
  （REQ-L4）。Rust は serde_json の再帰上限で従来から unknown として処理しており、
  Python/Rust が一致した。
- **パック形式へのフォールスルー**：`novelai_comment_pair` で、トップレベルの `prompt` が空
  などで pair にならない場合に、パック形式（`Comment` が JSON 文字列＋`Description`）の
  解析へフォールスルーする（Python・Rust 両方）。
- **inline_records の検証**：`tools/build_fixtures.py` の `_records_from_inline` で source
  （`SOURCES` 所属）と未知キー・欠落キー・型を検証し、誤りは SystemExit にする。
- **JSON の厳密さの境界**：Python を serde_json と同じ境界に合わせた（`1e999` 相当の
  非有限数、単独サロゲート、JSON 空白以外の先頭文字（`\x1c` 等）を拒否）。先頭・末尾の strip は
  JSON の空白（space/tab/CR/LF）だけに限定した（Python・Rust 両方）。

## D-32. 区切り入力の循環と JSON 境界の追加修正

- **区切り入力の循環**：解決器の区切り解決が深さを 0 に戻していたため、連結ノード同士が
  区切り入力を指し合うと循環で上限が効かず、Python は RecursionError、Rust はスタック
  オーバーフローになり得た。区切り解決にも深さを引き継ぎ（`_delimiter` / `delimiter` に
  depth を渡す）、区切りが未解決（循環・未対応ノード等）なら連結結果を未解決（None）と
  する（Python・Rust 両方）。回帰テストを追加。
- **JSON 境界の一致**：入れ子の深さ上限（コンテナ 127 段。128 段で拒否）と整数の範囲
  （f64 で有限に収まらない整数は拒否）を Python にも入れ、serde_json と揃えた。
- **strip の回帰テスト**：先頭・末尾の非 JSON 空白（U+00A0・U+3000・`\x0b` 等）と
  graph 経路（ComfyUI prompt の末尾 NBSP・`\x1c`）を Python・Rust 双方で固定した。
- **inline_records の検証**：`keyword` キーの欠落、非 str の source、`inline_records` が
  list でない場合、項目が dict でない場合も SystemExit にする。
- **版ゲート**：`pyproject.toml`・`__version__`・`rust/Cargo.toml` の版を
  `semantics_version` に揃え、`tests/test_docs.py` で四者の一致を検査する。

## D-33. JPEG COM 内 JSON の横展開

JPEG COM（0xFE）の本文を、NovelAI 設定 JSON だけでなく ComfyUI と SwarmUI の JSON にも
広げた。判定条件は PNG テキストチャンク側の構造判定を流用する。

- **ComfyUI prompt（API 形式）**：空でない JSON オブジェクトで、全ての値が `class_type`
  （文字列）を持つオブジェクト。ラッパ形式（`{"prompt": {...}}`）はその `prompt` が同じ条件を
  満たすとき。
- **ComfyUI workflow（UI 形式）**：`nodes` と `links` がともに配列の JSON オブジェクト
  （ラッパ形式 `{"workflow": {...}}` も可）。さらに `nodes` にノードらしい要素が最低 1 つ
  必要（D-36 で追加）。
- **SwarmUI**：既存の `sui_image_params` を持つ JSON。
- 優先順は NovelAI → ComfyUI → SwarmUI → A1111（テキスト形式）。汎用 JSON
  （`{"foo": "bar"}` 等）はどれにも該当せず検出しない。
- **実物の JPEG COM に ComfyUI／SwarmUI の JSON がある画像は確認していない（実物未確認）。**
  判定条件は PNG 側で使っている構造と同じ厳しさとし、汎用 JSON を弾くことを根拠にしている。
  合成フィクスチャで固定した。

## D-34. 空区切りの統一・深さの引き継ぎ・共有 DAG のメモ化

- **空区切りの統一**：連結ノードの区切り入力に明示された値（空文字列を含む）をそのまま
  区切りとして採用する（Python・Rust 両方）。未指定（キーが無い）のときだけ既定値に落とす。
  JPS の名前付き区切りは従来どおり名前を解決し、空文字列は空区切り。
- **EncoderPorts の深さ**：Python の EncoderPorts 経路で深さを 0 に戻していたのを Rust と
  同じく `depth + 1` に揃えた。深さ上限は 64（65 段目まで解決、66 段目で未抽出）。
- **共有 DAG のメモ化**：テキスト解決と条件付け解決にメモを入れ、共有 DAG の再評価を抑えた。
  メモは結果と消費したノードを持ち、深さ上限到達後も効くようキーに残り深さ（予算）を含める
  （D-36 で方式を確定）。
- **strip テスト**：末尾の U+3000・`\x0b` など非 JSON 空白のテストを Python・Rust 双方に
  追加した。
- **inline_records の keyword**：既知の keyword（None と振り分け対象のキー）以外は
  SystemExit にする（typo の検出）。

## D-36. 0.2.6 の修正

- **COM 内候補のフォールスルー**：JPEG COM 本文で上位候補（NovelAI / ComfyUI）の pair・抽出が
  不成立でも、同じ本文から該当する下位候補（SwarmUI・A1111）を収集する。優先順位は extract
  側で決まる。
- **workflow 候補の provenance**：正規化できない workflow 候補の `kind` を `comfyui.prompt` と
  誤表示していたのを直し、候補の種別（`comfyui.workflow`）を使う。`workflow` キーの本文が
  非 JSON の場合も `kind=comfyui.workflow`・`reason=unparsable` とする。
- **workflow 判定の構造チェック**：`nodes` が空配列・非ノード要素だけの JSON を workflow と
  みなさないよう、ノードらしい要素（`id` が非 null・`type` が文字列のオブジェクト）が最低 1 つ
  あることを要求する（COM 経路と `workflow` キー経路の両方）。これにより、そうした JSON が
  同じレコード群の `Description` を遮断しない。
- **bare 形式の API prompt 判定は現行維持**：空でない JSON オブジェクトで全値が
  `class_type`（文字列）を持つことを要求する（D-33 のまま）。緩めない。
- **メモ化の深さ上限修正**：深さ上限に到達した結果をメモに保存しなかったため、深さ上限を
  超える共有 DAG で指数的評価が復活していた。メモのキーに残り深さ（`MAX_DEPTH - depth`）を
  含める方式に変え、上限到達後も再利用できるようにした（Python・Rust 両方）。意味論は不変で、
  評価回数だけを削減する。Python はノード評価回数を数える回帰テスト、Rust は内部カウンタの
  単体テストでメモ化を検証する。
- **build_fixtures の組み合わせ検証**：`inline_records` の source と keyword の組み合わせが
  振り分け規則に合わない場合（例：`PngText` に `UserComment`、`JpegComment` に keyword 付き）
  を SystemExit にする。
- **フィクスチャの再生成**：`tools/fixture_manifest.json` を `inline_records` だけに整理し、
  `tools/build_fixtures.py` が外部の採取物なしで全フィクスチャを再生成できるようにした
  （`--check` が常に実行可能）。
- **ドキュメントの公開向け改訂**：仕様書・README・decisions・verification を公開ライブラリの
  文書として書き直し、作業経緯・私的なパス・私的な件数・他の実装名を除いた。不要になった
  内部向け文書を削除した。
- **版**：`semantics_version` と配布物の版を **0.2.5 → 0.2.6** に揃えた（抽出結果が変わる
  修正を含むため）。

## 未解決事項（残り）

1. **D-15 の対象外ノード**（`ConditioningAverage` / `ConditioningMultiply` など）をどう扱うか。
   現状は対象外のまま（未抽出）。
2. **旧 InvokeAI `sd-metadata`**（D-21 で対象外）: キー構造が確定したら追随する。
3. **キーワード `sui_image_params` 単体のレコード経路**: 現状の振り分け対象外。
4. **DPRandomGenerator と上流の `String Literal (Image Saver)`**: 未対応（D-23）。
5. **実物の JPEG COM に ComfyUI / SwarmUI の JSON が入ったサンプル**: 未確認（合成フィクスチャ
   のみ）。
6. **先行実装の意味論との差異**: 本ライブラリ側の意味論を正とし、食い違いが見つかった場合は
   利用側で追随するかを個別に判断する。
