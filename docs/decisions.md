# 実装上の判断（decisions）

- 対象：`docs/prompt-extract-library-spec.md` v0.1（REQ-L1〜L14）
- semantics_version：**0.1.0**（この判断集は 0.1.0 の実装に対するもの）

仕様 `docs/prompt-extract-library-spec.md` が決めていない点、または仕様の記述だけ
では実装が一意に決まらない点について、採用した判断と理由を残す。仕様の変更が
必要になるものは「未解決事項」に分けてある。

## D-1. 出力の `provenance` は構造体（dict）にする

仕様 §1.3 は `provenance` の例として `comfyui.prompt` のような文字列を挙げ、
§4.3 は「各アンカーの解決結果は provenance 側の詳細として残す」としている。
文字列だけでは両方を満たせないため、`{"kind": "...", ...}` の dict にした。

- 常に `kind` を持つ（`comfyui.prompt` / `comfyui.workflow` /
  `comfyui.parameters_fallback` / `novelai.comment_uc` / `novelai.comment_prompt` /
  `a1111.parameters` / `swarmui.sui_image_params` / `invokeai.invokeai_metadata` /
  `unknown.description` / `unknown` / `none` / `error`）。
- 未抽出の理由は `reason`（`no_anchor` / `no_text` / `anchor_mismatch` / `no_pos` /
  `read_error`）に入れる。
- 複数アンカーがあるときは `anchors`（アンカーごとの `pos`/`neg`）を入れる。
  一致した場合も入れ、どれが本線かは決めない（§4.3）。

## D-2. `pos` が `None` のときだけ未抽出

仕様 §1.3 の「未抽出を状態で表し、空文字列と混同しない」に合わせ、未抽出は
`pos = null` / `neg = null` / `status = "unextracted"` で表す。抽出済みで neg が
無い場合は `neg = ""`（§6.3）。

空文字列リテラルのテキストノード（`text: ""`）は「プロンプトが無い」として
未抽出側に倒す。空のプロンプトを pos として採用すると `prompt_hash` が
「空文字列のプロンプト」と衝突するため。

## D-3. 複数テキストフィールドのエンコーダは、同一本文のときだけ採用

`CLIPTextEncodeSDXL`（`text_g`/`text_l`）、`CLIPTextEncodeFlux`（`clip_l`/`t5xxl`）、
`CLIPTextEncodeSD3` などは 1 ノードが複数の本文を持つ。仕様 §1.3 の pos は 1 本の
文字列であり、異なる 2 つの本文を連結すると「実際に符号化された 1 本の
プロンプト」ではなくなる（`prompt_hash` の意味が変わる）。

- 非空の本文が 1 つだけ → それを採用。
- 複数あるが全て同一 → それを採用。
- 異なる本文が複数 → **決めない**（未抽出）。本文は `unconnected_texts` に残す。

代替案（`\n` で連結する）は採らなかった。連結順序や区切りが仕様に無く、
importer の `prompt_hash` と比較できない値を作ってしまうため。

## D-4. テキストを出すノードが CONDITIONING の位置に繋がっている場合は本文を採る

アンカーの `positive`/`negative` 入力（役割がキーで明示されている）に、
`PrimitiveString` や `Text Concatenate` のような STRING ノードが直接繋がって
いるグラフがある（aiMetaViewer の縮約フィクスチャ、および実 workflow の
`Efficient Loader` 系）。型としては CONDITIONING ではないが、役割はアンカー側で
決まっており、本文も明示されているため、その本文をその役割のテキストとして採る。

逆方向（`Efficient Loader` の `positive` に `CLIPTextEncode` が繋がる形）も同じ
判断で許容する。どちらも「役割は明示・本文は明示」であり、推測ではない。

## D-5. `clean_whitespace` などの整形系ウィジェットは適用しない

WAS の `Text Concatenate` には `clean_whitespace` があるが、REQ-L3（正規化を
しない）に従い適用しない。連結の区切りだけを `delimiter` から取る。

## D-6. JPS の名前付き区切りは aiMetaViewer の対応表を採る

`Text Concatenate (JPS)` の `delimiter` は `comma` / `space` / `newline` などの
名前で保存される。aiMetaViewer の実装（`NAMED_DELIMITERS`）と同じ対応
（`comma` → `", "`、`space` → `" "`、`newline` → `"\n"`、`none` → `""`）を採る。
名前が表に無い場合は生の文字列をそのまま区切りとして使う。

## D-7. `Efficient Loader` / `easy fullLoader` は「役割付きテキスト入力＋役割付き出力」

`Efficient Loader` は `positive`/`negative` というテキスト入力を持ち、出力
スロット 1/2 が CONDITIONING の pos/neg である。実プロンプト 16 枚で
「アンカーの `positive` → `Efficient Loader` のスロット 1」「`negative` → スロット 2」
を確認した。`KSampler (Efficient)` は同じノードの 1/2 出力を下流アンカーへ中継する
（実プロンプト 22 枚）。この 2 つは `ENCODER_PORTS` / `ANCHOR`（出力スロット付き）
として表に持つ。

`easy fullLoader` は実サンプルが無く、aiMetaViewer の表（スロット 4/5）を根拠に
同じ扱いにした。根拠は表の `verified` に明記してある。

## D-8. 未裏取りのノードは表に入れない

実サンプルで `class_type` と役割を確認できていないものは表に入れない。表に無い
ノードは辿りを止め、未抽出として返す（REQ-L10）。追加は「実コードの
`NODE_CLASS_MAPPINGS` か実プロンプトでの裏取り」が取れてから行う（§4.2）。
`KSampler Adv. (Efficient)` とカスタム guider は実物が 0 のため、いまは入れていない。

## D-8b. シンク／スケジュール等の終端は表に行を置かない

仕様 §4.2 の分類「シンク／スケジュール等の終端の扱い」は、`SaveImage` /
`PreviewImage` / `BasicScheduler` / `KSamplerSelect` / `RandomNoise` などの行を
**置かない**ことで表現する。これらは CONDITIONING の経路に現れずテキストも
出さないため、表に無いノード＝辿らない（未解決）で正しく止まる。行を足すのは
「終端なのに辿りを止めてはいけない」実例が出たときに限る。

## D-8c. 実物で裏取りして表に追加したノード（Phase 1）

棚卸し doc §2.3.1 の「表に無いが頻出するノード」のうち、実物で意味論を確認できた
ものだけを追加した。根拠は DB コーパスの実プロンプト（同一の入力キー集合）である。

| `class_type` | 追加した意味論 | 実物の根拠 |
|---|---|---|
| `KSampler //Inspire` | アンカー（`positive`／`negative`） | 1,109 ノード／1,022 ページで入力キーが同一 |
| `CR Combine Prompt` | 連結（`part1`〜`part4`、区切りは `separator`） | 552 ページで全ページ同形。part は `DF_Text_Box` の `Text` に接続 |
| `CR Text Concatenate` | 連結（`text1`／`text2`、区切りは `separator`） | 36 ページで同形 |
| `WeiLinComfyUIPromptAllInOneNeg` | 純テキスト保持者（`negative`） | 552 ページで同形。役割は消費側（`Efficient Loader.negative`）が決める |

これらと D-11・D-12 の修正により、DB コーパス 2,801 ページのうちグラフから
抽出できるページが大きく増えた。最終値（1,020＋17 ページ）と内訳は
`docs/phase0-inventory.md` §6 に実測値として残す。

## D-9. `source` は「pos を採った生成元」、採れなければ「判定できた最上位」

- pos を採った候補の生成元を `source` にする（優先順位は importer §6.1）。
- どの候補からも pos が取れない場合は、判定できた生成元のうち優先順位が最上位の
  ものを `source` にする（importer §6.1 の総括）。
- レコードが 1 件も無い → `none`。読み取り失敗（呼び出し側が `read_error=True` を
  渡す）→ `error`。判定できた生成元が無い → `unknown`。
- `parameters` が JSON（SwarmUI 形式）のときは A1111 として解釈しない
  （importer §6.7）。このため `aimv-structured-parameters` は `source=swarmui` に
  なる（aiMetaViewer の表示上の生成元とは一致しないが、仕様の優先順位どおり）。

## D-10. JSON でない `prompt` キーでも comfyui と判定する

importer §6.1 の総括「`prompt` キーがあれば comfyui」に従い、生成元の判定は
本文の解析成否と独立に行う。壊れた JSON は辿らず未抽出（`reason: no_text`）。

## D-11. 非標準 JSON 定数（NaN / Infinity）は拒否する

ComfyUI の API 形式 `prompt` には、ウィジェットの評価結果が NaN のとき
Python の `json.dumps` が書き出す bare `NaN` が現れる（実コーパスで 2,801 ページ中
約 1,000 ページ）。importer は `serde_json` で解析するため、これを含む本文は
「JSON として解析できない」扱いになる（importer 仕様 §6.4）。

本ライブラリも `json.loads(..., parse_constant=...)` で拒否し、importer と同じ境界に
合わせた。結果は `unextracted`（`reason=unparsable`）で、`parameters` があれば
REQ-L11 のフォールバックが発火する。Python の既定（NaN を受理）に合わせると、
importer が未抽出にしたページを抽出してしまい `prompt_hash` の比較が壊れる。

## D-12. 空の `populated_text` と「全部空の連結」は確定した空文字列

- `ImpactWildcardProcessor` などで `populated_text` が存在して空文字列なら、
  「空として符号化された」という確定した事実なので `""` を返す（未解決にしない）。
- 連結ノードのパーツがすべて空文字列だった場合も、`""` を返す（未解決にしない）。
  パーツ自体が未解決（表に無いノード等）のときは、従来どおり連結結果を決めない。

この区別がないと、実物で多用される「空の Wildcard を連結鎖に挟む」形
（DB コーパスで多数）が未抽出になる。

## D-13. `provenance.reason` に `unparsable` を追加

`prompt`／`workflow` キーはあるが JSON として読めない場合、`kind` は
`comfyui.prompt`、`reason` は `unparsable` とする。`no_text`（読めたが本文が
取れない）と区別するため。

## D-14. semantics_version の初版は `0.1.0` に固定する

REQ-L14 は「抽出結果が変わる変更では版を上げる」としている。本リポジトリは
まだ公開しておらず、Phase 1 の初版を確定する前の表拡張（D-8c・D-11・D-12）は
初版に含める。したがって **初版は `0.1.0`** とし、公開後の変更では必ず版を上げる。
初版に含まれる意味論は本書と `docs/phase0-inventory.md` §6 の実測で固定する。

## 未解決事項（仕様判断が要る）

1. **条件付けの結合・加工の扱い**：`ConditioningConcat` /
   `ImpactConcatConditionings` / `ConditioningCombine` を経由する pos は、
   現状すべて未抽出になる（DB コーパス内は 0 件だが、pixiv の層化抽出では 17 件）。
   「結合側を pos とみなす」等の規則を仕様に足すかどうかは未決。
2. **複数フィールドエンコーダの合成**（D-3）：`text_g`/`text_l` を 1 本に
   まとめる規則を仕様に置くか。
3. **InvokeAI 旧 `sd-metadata` 形式**：importer §6.1 の表への追記待ち
   （importer 仕様では Phase 3）。本ライブラリでも未実装。
4. **`provenance` の形**（D-1）：利用側（triage／importer）が dict を受ける前提で
   よいか。文字列が必要ならアダプタを用意する。
