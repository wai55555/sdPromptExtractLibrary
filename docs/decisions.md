# 実装上の判断（decisions）

- 対象：`docs/prompt-extract-library-spec.md` v0.1（REQ-L1〜L14）
- semantics_version：初版 0.1.0、現行 **0.2.5**（D-18・D-19・D-30・D-31・D-32・D-33・D-34）
- 配布物の版：**0.2.4**（`pyproject.toml`・`__version__`・`rust/Cargo.toml`。semantics_version とは別系統で、リリース時に上げる）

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
まだ公開しておらず、Phase 1 の初版を確定する前の変更（D-8c・D-11・D-12・D-15 の
U-L6 対応）は初版に含める。したがって **初版は `0.1.0`** とし、公開後の変更では
必ず版を上げる。初版に含まれる意味論は本書と `docs/phase0-inventory.md` §6 の
実測で固定する。今回の U-L6 追加も初版前の変更として `0.1.0` に含める
（版を上げない理由: 未公開・利用側の照合実績がまだ無い・初版の意味論として
仕様書 §9 の決定をそのまま反映しただけ）。

## D-15. 結合ノードの採用規則（U-L6 の実装）

`ConditioningConcat` / `ImpactConcatConditionings` / `ConditioningCombine` は、
**入力ごとに同じ役割で解決を試し、全部解決できたときだけ**その役割の本文として
入力順に連結する（区切り文字は入れない）。次の実装詳細を採る。

- 入力順: `ConditioningConcat` は `conditioning_to` → `conditioning_from`、
  `ConditioningCombine` は `conditioning_1` → `conditioning_2`、
  `ImpactConcatConditionings` は `conditioning1..N` の**番号順**（文字列順ではない）。
- `ConditioningConcat` / `ConditioningCombine` は入力が両方そろっていることを要求する
  （コア定義で必須のため）。`ImpactConcatConditionings` は存在する入力を全部要求する。
- 役割の混在は「相手側の役割でしか解決できない入力」として自然に失敗する
  （例: `LTXVConditioning` の負側出力を pos 側の Combine に混ぜる）。
- 未解決の入力が 1 つでもあれば未抽出。失敗した方向の試行で「消費」した印は
  巻き戻し、本文は `unconnected_texts` に残す。
- `ConditioningAverage` / `ConditioningMultiply` は U-L6 の対象外なので、従来どおり
  役割を決めない（決定内容と異なる規則を足さない）。

## D-16. U-L10（連結内の空エンコーダ）の実装

仕様書 §9 の U-L10（2026-12-08 決定）を次のように実装した。

- U-L6 の結合ノード（`ConditioningConcat` / `ImpactConcatConditionings` /
  `ConditioningCombine`）の各入力について、通常の役割解決が `None` になったとき、
  その入力が **`text=""` のエンコーダへの直リンク**なら `""` として連結する
  （空エンコーダは "" に解決できる。未解決入力とは扱わない）。
- 連結結果が空文字列（＝全部の入力が空）のときだけ未抽出（`reason=no_text`）。
  片方だけ空なら、もう一方の本文がそのまま採用される。
- アンカー直結の空エンコーダは従来どおり未抽出（D-2）。U-L10 は連結の内側だけ。
- リレー越しの空エンコーダは対象外（直リンクのみ）。実コーパスの該当 5 件は
  すべて直リンクで、U-L10 により結合の解決は成功した（残る未抽出理由は
  §4.3 の複数アンカー不一致に変わる）。

`semantics_version` の判断: **0.1.0 のまま**（D-14 の規則）。理由は、
(a) リポジトリが未公開で利用側の照合実績がまだ無い、(b) U-L10 が変えるのは
「連結の内側に空エンコーダがある場合」だけで、DB コーパス（35,631 ページ）には
結合ノードが 0 件のため importer の `prompt_hash` 33,183 件には影響しない、
(c) 初版の意味論として §9 の決定を反映しただけ、の 3 点。

## D-17. U-L11（CR 連結ノードの空パーツ・未接続パーツ）の実装

仕様書 §9 の U-L11（2026-12-08 決定）を次のように実装した。

- `CR Combine Prompt` / `CR Text Concatenate` は「全パーツが接続されていること」を
  要求する（`strict_parts`）。未接続のパーツが 1 つでもあれば、その連結全体を
  未抽出にする。
- 接続されているパーツは、空文字列でも区切りを挟んで連結に含める
  （ソースの `part1 + separator + part2 + ...` と同じ）。たとえば
  `a, "", c, d` に `separator=","` なら `"a,,c,d"`。
- 他の連結ノード（JPS・StringConcatenate 等）は従来どおり空パーツを飛ばす。
  U-L11 の対象は CR の 2 ノードだけ。
- フィクスチャ: `comfyui-prompt-cr-combine-empty-part`、
  `comfyui-prompt-cr-combine-unconnected-part`、
  `comfyui-prompt-cr-text-concat-empty-part`、
  `comfyui-prompt-cr-text-concat-unconnected-part`（いずれも実コーパスに
  該当例が無いため合成。注記に明記）。

## D-18. semantics_version を 0.2.0 に上げる（Phase 2 移行）

§8 実測（`docs/phase2-section8-measurement.md`）で、移行により **841 ページ**が
未抽出→抽出済みに変わり、`prompt_hash` の異なり数も 11,215 → 11,593 に増える。
抽出結果が変わる変更のため、REQ-L14 に従い版を上げる。

- 版: `0.1.0` → **`0.2.0`**（Python・Rust・フィクスチャで同じ値）。
- 理由: 移行後は importer DB に「旧意味論（0.1.0 相当）で作られた既存行」と
  「新意味論（0.2.0）で取り込む行」が共存しうる。§8 の実測を根拠に再取り込みの
  要否を判断する利用側が、版の違いとバグを区別できる必要がある。
- 0.1.0 の間は未公開だったため、U-L6／U-L10／U-L11 の各決定は初版に含めた（D-14）。
  0.2.0 はその初版の意味論を、移行という公開相当の節目で固定した版として扱う。
- 既存 DB の `prompt_hash` 33,183 件は 0.2.0 でも同じ値になる（§8 実測で確認）。

## D-19. U-L12（CR Text Concatenate の連結順）の実装

仕様書 §9 の U-L12（2026-12-08 決定）を実装した。

- `CR Text Concatenate` のウィジェット順を表に宣言した
  （`widgets = ("text1", "text2", "separator")`。Comfyroll の `INPUT_TYPES` の
  宣言順と同じ）。UI 形式で `widgets_values` の配列が宣言順と同数なら、
  配列順をそのまま `text1` → `text2` → `separator` に対応づける。
- API 形式（`text1`／`text2` が入力キー）は従来どおりキー名で解決する。
- 実サンプルでの確認（`docs/verification.md` §7）:
  - DB コーパスの 36 ノードはすべて `text1`／`text2` がリンクで
    `widgets_values = [""]`（`separator` のみ）。配列順は
    「forceInput でないウィジェット（separator）」の宣言順と一致した。
  - `text1`／`text2` がウィジェットとして保存された実物は、DB コーパスにも
    E: の層化抽出 13,893 枚にも **無い**（実物なし）。そのため配列順 =
    連結順となる実例は合成フィクスチャで固定した。
  - 36 ページは CR Text Concatenate ではなく `DPRandomGenerator`（未対応ノード）
    がアンカーの上流にあり未抽出のまま。U-L12 の実装で抽出済みに変わるページは
    DB コーパスでは **0**。
- フィクスチャ: `comfyui-workflow-cr-text-concat-widget-order`（合成）。
- `semantics_version`: **0.2.0 → 0.2.1**（D-18 の規則に従う）。理由は、
  (a) UI 形式で `widgets_values` に text1/text2 が入るグラフの抽出結果が変わる
  （意味論の変更）ため版を上げる、(b) ただし DB コーパス・13,893 枚の層化抽出では
  該当する実物が 0 件で、既存の抽出結果は変わらない（パッチ版）。

## D-20. U-L13（複数アンカー不一致）の再確認

仕様書 §9 の U-L13（2026-12-08 再確認）をそのまま維持する。実装変更はない。
複数アンカーが同一の pos/neg ペアに解決できない場合は未抽出（§4.3 / U-L2）とし、
アンカーへの優先順位付けは行わない。フィクスチャ
`comfyui-prompt-multi-anchor-mismatch` / `...-unresolved` がこの規則を固定する。

## D-21. U-L14（旧 InvokeAI sd-metadata）の再確認

仕様書 §9 の U-L14（2026-12-08 再確認）をそのまま維持する。実装変更はない。
旧 `sd-metadata` は対象外（U-L8）とし、importer 仕様側のキー構造の確定を待つ。
DB コーパスと 13,893 枚の層化抽出に該当は 0 件（D-22 の所見）。

## D-22. importer §6 の移行と U-L3（Phase 2）

> 注: 当初 D-19 として記録したが、U-L12〜U-L14 の指示で D-19〜D-21 を
> U-L12〜U-L14 に割り当てるため、本項目を D-22 へ改番した（内容は同じ）。

`sdGalleryImporter` の抽出（§6）を本ライブラリの Rust 実装へ移した。

- importer の `extract::analyze` は `RecordData` を `prompt_extract::Record` に変換して
  `prompt_extract::extract` を呼ぶだけになった（意味論の実装はライブラリに一本化）。
  `fast_meta::Source` は本ライブラリの Source 名（`PngText` 等）へ対応づける。
- U-L3（workflow 形式のみ画像の DB 側抽出）は、ライブラリが `workflow` を候補に
  含めることで有効になる。追加のフラグは持たない。
- 検証（`sdGalleryImporter/examples/verify_section8.rs`、DB は読み取り専用）:
  35,631 ページで **変わらない 33,183／未抽出→抽出 841／内容変化 0／未抽出への退行 0／
  両端未抽出 1,607**。workflow 形式のみのページは 0 件、その新規抽出も 0 件。
  DB の mtime は不変（`2026-12-07 14:12:35`）。§8 実測と一致した。
- 再取り込みの判断材料: 841 ページは移行後に `prompt_hash` が付く（triage の照合対象に
  なる）。1,237 ページは本文同一で `source` ラベルだけが `a1111`→`comfyui` に変わる。
  33,183 ページは不変。再取り込みの要否・範囲は importer 仕様側の判断（本作業では
  本番 DB へ書き込んでいない）。
- 移行で落ちた旧経路（所見）: importer が持っていた InvokeAI 旧 `sd-metadata` の抽出と、
  キーワード `sui_image_params` 単体のレコード経路は、本ライブラリの対象外
  （U-L8 と §6.1 の表）のため移行後に抽出されない。DB コーパスと 13,893 枚の
  層化抽出では該当 0 件だった。扱いは importer 仕様側の判断が必要（未解決）。

## D-23. U-L15（DPRandomGenerator は対応ノードにしない）

仕様書 §9 の U-L15（2026-12-10 決定）をそのまま記録する。実装変更はない。

- DPRandomGenerator（comfyui-dynamicprompts）は対応ノードとして追加せず、
  未抽出のままにする。
- 理由: メタデータに残るのは生成文ではなくテンプレートであり、`save_to_metadata` が
  未設定の実サンプルでは生成文が残らない。テンプレートを pos として抽出すると
  `prompt_hash` が実際の生成文を指さなくなる。
- 実サンプル確認（`docs/dprandomgenerator-check.md`）: 36 ページすべてで
  DPRandomGenerator は pos 側の CLIPTextEncode に直結しているが、
  `save_to_metadata` は 36/36 が未設定（ノード版 `3f2fff3` に項目自体が無い）。
  `dynamicprompts` エントリも 0 件。テンプレートは上流の
  `String Literal (Image Saver)`（同じく未対応）にある。
- 実装は現状のまま（表に DPRandomGenerator を追加しない）。

## D-24. U-L17（空白は原文保持）と現行実装の根拠

仕様書 §9 の U-L17（2026-12-10 決定）をそのまま記録する。実装変更はない。
ライブラリは pos/neg を**原文のまま**返し、空白の正規化（trim・改行除去・
複数空白の圧縮など）を行わない。aiMetaViewer の空白正規化は表示層の差として分離し、
抽出結果の同一性判定には使わない。

現行実装が原文保持であることの根拠（読み取り確認）:

| 箇所 | 根拠 |
|---|---|
| `src/prompt_extract/flat.py` `split_a1111`（L61〜） | 行分割の定義（末尾 `\r` の除去・末尾空行の除去・末尾 `Steps:` 行の除去）と、`Negative prompt:` ラベル直後の空白 1 個の除去だけを行う。pos/neg の本文は `lines.join("\n")` でそのまま返す（trim しない） |
| `src/prompt_extract/resolver.py` `_fields_text`（L269〜、`texts[0]` を返す L289） | エンコーダのフィールド値をそのまま返す。`text` の前後空白を加工しない |
| `src/prompt_extract/resolver.py` `_concat`（L344〜） | パーツを区切り文字で `join` するだけで、パーツ本文の trim をしない |
| `src/prompt_extract/extract.py` `_result`（L50〜、`neg=(neg or "")` L56） | pos/neg をそのまま結果へ渡す。空 neg を `""` にするだけで本文は加工しない |
| `src/prompt_extract/` の `strip`／`trim` 使用箇所 | `flat.parse_json_object`（JSON 判定前の本文 strip）と `graph.normalize`（JSON 検出前の strip）の 2 箇所のみ。どちらも抽出する pos/neg の文字列には影響しない |
| Rust `rust/src/flat.rs` `split_a1111`（L47〜）／`resolver.rs` `fields_text`（L271〜）・`concat`（L353〜）／`extract.rs` `result`（L38〜） | Python と同じ。`trim` は `flat.rs` の JSON 判定と `graph.rs` の JSON 検出のみ |
| テスト | `tests/test_flat.py::A1111SplitTest::test_no_normalization_of_prompt_text`（前後の空白を保持）と `tests/test_comfyui.py::ApiFormatTest::test_no_normalization`（改行・空白を保持）が通る |
| フィクスチャ | `fixtures/a1111/a1111-parameters-split.json` の neg は末尾に空白を含む（`, 3d, lips, `）まま期待値になっている |

原文保持でない箇所は見つからなかった（trim・改行除去・空白圧縮は無い）。

## D-25. semantics_version は 0.2.1 のまま（U-L15・U-L17 反映時）

U-L15・U-L17 は仕様の記録のみで、抽出結果を変える実装変更を行っていない。
したがって `semantics_version` は **0.2.1 のまま**とする（D-14・D-19 の規則どおり、
結果が変わらないため版を上げない）。Python（`src/prompt_extract/version.py`）、
Rust（`rust/src/version.rs`）、フィクスチャ 42 件の `expected.semantics_version` は
すべて 0.2.1 で一致している。

U-L16・U-L18・U-L19 の反映時も同じ判断（実装変更なしのため **0.2.1 のまま**）で、
Python・Rust・フィクスチャの版表示は 0.2.1 で揃っている（`docs/decisions.md` D-26〜D-28）。
U-L20 の反映時も同じ（**0.2.1 のまま**、D-29）。

## D-26. U-L16（aiMetaViewer への規則の取り込みは部分的）

仕様書 §9 の U-L16（2026-12-10 決定）をそのまま記録する。実装変更はない。

- aiMetaViewer への規則の取り込みは**部分的取り込み**とする。aiMetaViewer は Web 拡張で
  あり軽量化が前提のため、規則ごとに負ケース（大半の画像）の処理コストで判定し、
  重い処理になる規則は見切って取り込まない。全件一括の取り込み／不採用はしない。
- 実施は aiMetaViewer 側の作業として切り分ける（本 dispatch では実施しない）。

## D-27. U-L18（未接続テキストは aiMetaViewer でも positive にしない）

仕様書 §9 の U-L18（2026-12-10 決定）をそのまま記録する。実装変更はない。

- 未接続テキストの扱いは aiMetaViewer 側もライブラリに揃え、positive に列挙せず分離する。
- 実施は aiMetaViewer 側の作業として切り分ける（本 dispatch では実施しない）。
  ライブラリ側は既に `unconnected_texts` として分離している（§4.4・D-2）。

## D-28. U-L19（フラット形式は二重実装のまま閉じる）

仕様書 §9 の U-L19（2026-12-10 決定）をそのまま記録する。実装変更はない。

- フラット形式（NovelAI／A1111／SwarmUI／InvokeAI）の pos/neg 意味論は、
  importer §6／ライブラリと aiMetaViewer 自身のパーサで**二重実装のまま受け入れて閉じる**。
  正は importer §6／ライブラリ側とし、食い違いが見つかった場合はライブラリ側へ寄せて
  重複を解消する。新たな適合確認作業は起こさない。
- 補足（2026-12-10 05:13 JST）: aiMetaViewer は「いらない処理はさせない」方針のため、
  フラット形式についてライブラリ水準の抽出（§6 意味論への適合）は行わず、
  ビューア側は保存内容の安い表示のまま。「新たな適合確認作業は起こさない」を補強する。
- 本 dispatch では適合確認作業を行っていない（Phase 3 の確認結果は既存の記録のまま）。

## D-29. U-L20（U-L16 の部分的取り込みの内訳）

仕様書 §9 の U-L20（2026-12-10 決定）をそのまま記録する。実装変更はない。

- U-L16 の部分的取り込みの内訳として、**U-L6／U-L10／U-L11 は aiMetaViewer への
  取り込み対象に確定**する（該当ノードがある workflow でのみ効き、負ケースの
  コストがほぼゼロのため）。
- **§4.3 とフォールバックは aiMetaViewer 側で個別に判定**する。
- 実施はいずれも aiMetaViewer 側の作業として切り分ける（本 dispatch では実施しない）。
- ライブラリ側の実装・フィクスチャ・仕様の意味論は変更しない。

`semantics_version` の扱い: 本 dispatch は記録のみで実装変更がないため
**0.2.1 のまま**（D-25 の追記を参照）。Python・Rust・フィクスチャ 42 件の版表示は
0.2.1 で一致している。

## D-30. JPEG COM の NovelAI 設定 JSON 対応（0.2.2）

JPEG の COM（0xFE）本文が NovelAI 設定 JSON のときに、PNG の `Comment` JSON と
同じ扱いで pos/neg を抽出するようにした（実装: `flat.collect` の `JpegComment` 経路）。

- 判定条件は分類器（sdMetaImageSorter）と同じ構造確認に揃えた:
  - 設定キー（`uc` / `sampler` / `scale` / `seed` / `steps` / `strength` / `noise` /
    `noise_schedule` / `sm` / `sm_dyn` / `n_samples` / `cfg_rescale`）を 2 個以上持つ、または
  - `Comment`（文字列）と `Description` を持つパック形式。
- 抽出は既存の NovelAI JSON 解析（`novelai_pair`）を再利用する。pos は `prompt`
  （パック形式では `Description`）、neg は `uc`。`provenance.kind` は既存の
  `novelai.comment_uc` / `novelai.comment_prompt` をそのまま使う。
- NovelAI 設定 JSON でない COM（通常テキスト・他形式の JSON・A1111 形式・SwarmUI）の
  既存挙動は変えない。
- 公開 API のシグネチャ・戻り値の意味は変えていない（抽出対象の追加のみ）。
- 実物確認（読み取りのみ）: `Ibuki Chikan 0803/NovelAI_img` の JPEG 30 件すべてで
  pos/neg が抽出できた（ファイルの移動・変更なし）。
- `semantics_version`: **0.2.1 → 0.2.2**（抽出結果が変わる変更のため REQ-L14 に従い
  パッチ版を上げる）。Python・Rust・フィクスチャ 43 件の版表示を 0.2.2 に統一。
  タグ・リリース・CHANGELOG は本リポジトリに運用が無いため行っていない。
- 利用側（sdGalleryImporter）: パス依存（`../sdPromptExtractLibrary/rust`）のため
  依存指定の変更は不要。ビルド時に `Cargo.lock` の版が 0.2.2 に更新される
  （利用側での再ビルドとテスト再実行が必要）。
- 仕様書 §3 はフラット形式の規範を importer §6.1〜§6.3・§6.7 に委ねている。
  importer 仕様 §6.7 の COM の記述（A1111 形式のみ）には NovelAI COM の記載が
  無いため、仕様側の追記は利用側の判断とする（本 dispatch では仕様書は未変更）。

## D-31. JSON 境界とパック形式の修正（0.2.3）

JPEG COM の NovelAI JSON 対応（0.2.2）に対する指摘を反映した。

- **深いネストの JSON で RecursionError が漏れる**: `flat.parse_json_object` と
  `graph.normalize` で `RecursionError` も捕捉し、None（解析できない）として扱う
  （REQ-L4「例外で呼び出し側の処理全体を止めない」）。Rust は serde_json の再帰上限で
  従来から unknown として処理しており、Python/Rust が一致した。
- **パック形式へのフォールスルー**: `novelai_comment_pair` で、トップレベルの
  `prompt` が空などで pair にならない場合に、パック形式（`Comment` が JSON 文字列＋
  `Description`）の解析へフォールスルーするようにした（Python・Rust 両方）。
- **必須ケース**: `tests/test_fixtures.py` の必須フィクスチャ一覧に
  `jpeg-com-novelai-json` を追加した。
- **inline_records の検証**: `tools/build_fixtures.py` の `_records_from_inline` で
  source（`SOURCES` 所属）と未知キーを検証し、誤りは SystemExit にする。
- **JSON の厳密さの境界**: Python を serde_json と同じ境界に合わせた（`1e999` 相当の
  非有限数、単独サロゲート、JSON 空白以外の先頭文字（`\x1c` 等）を拒否）。
  先頭の strip は JSON の空白（space/tab/CR/LF）だけに限定した（Python・Rust 両方）。
- **検証文書のパス**: `docs/verification.md` の新規行から私的なフルパスを落とし、
  件数と結果だけを残した。
- `semantics_version`: **0.2.2 → 0.2.3**（抽出結果が変わるのはパック形式の
  フォールスルーと JSON 境界の変更、例外→未抽出の変更。REQ-L14 に従いパッチ版を上げる）。
  Python・Rust・フィクスチャ 43 件の版表示を 0.2.3 に統一。

## D-32. 区切り入力の循環と JSON 境界の追加修正（0.2.4）

- **区切り入力の循環**: 解決器の区切り解決が深さを 0 に戻していたため、連結ノード同士が
  区切り入力を指し合うと循環で上限が効かず、Python は RecursionError、Rust はスタック
  オーバーフローになり得た。区切り解決にも深さを引き継ぎ（`_delimiter` / `delimiter` に
  depth を渡す）、区切りが未解決（循環・未対応ノード等）なら連結結果を未解決（None）と
  する（Python・Rust 両方）。回帰テストを追加。
- **JSON 境界の一致**: 入れ子の深さ上限（コンテナ 127 段。128 段で拒否）と整数の範囲
  （f64 で有限に収まらない整数は拒否）を Python にも入れ、serde_json と揃えた。
- **strip の回帰テスト**: 先頭・末尾の非 JSON 空白（U+00A0・U+3000・末尾 NBSP）と
  graph 経路（ComfyUI prompt）を Python・Rust 双方で固定。`docs/verification.md` §9 の
  source の記述を経路ごとに直した。
- **inline_records の検証**: `keyword` キーの欠落、非 str の source（list 等）、
  `inline_records` が list でない場合、項目が dict でない場合も SystemExit にする。
- **版ゲート**: `pyproject.toml`・`__version__`・`rust/Cargo.toml` の版を
  `semantics_version` に揃え、`tests/test_docs.py` で四者の一致を検査する。
- **文書の簿記**: 判断記録とテストの見出しから外部の指摘番号を外し、内容の見出しに
  した。README・`docs/phase0-inventory.md` の版来歴に 0.2.1〜0.2.4 の経緯を反映した。
- `semantics_version`: **0.2.3 → 0.2.4**（区切り循環の入力と JSON 境界の入力で抽出結果が
  変わるため。REQ-L14 に従いパッチ版を上げる）。Python・Rust・パッケージ版・フィクスチャ
  43 件を 0.2.4 に統一。

## D-33. JPEG COM 内 JSON の横展開（0.2.5）

JPEG COM（0xFE）の本文を、NovelAI 設定 JSON だけでなく ComfyUI と SwarmUI の
JSON にも広げた。判定条件は PNG テキストチャンク側の構造判定を流用する。

- **ComfyUI prompt（API 形式）**: 空でない JSON オブジェクトで、全ての値が
  `class_type`（文字列）を持つオブジェクト。ラッパ形式（`{"prompt": {...}}`）は
  その `prompt` が同じ条件を満たすとき。
- **ComfyUI workflow（UI 形式）**: `nodes` と `links` がともに配列である
  JSON オブジェクト（ラッパ形式 `{"workflow": {...}}` も可）。
- **SwarmUI**: 既存の `sui_image_params` を持つ JSON（従来の判定に準拠）。
- 優先順は NovelAI → ComfyUI → SwarmUI → A1111（テキスト形式）。汎用 JSON
  （`{"foo": "bar"}` 等）はどれにも該当せず検出しない。
- 実物の JPEG COM に ComfyUI／SwarmUI の JSON がある画像は確認していない
  （実物なし）。判定条件は PNG 側で使っている構造（全ノードの class_type、
  nodes＋links 配列）と同じ厳しさとし、汎用 JSON を弾くことを根拠にしている。
  合成フィクスチャ 6 件（prompt／workflow／SwarmUI／負例 3 件）で固定した。
- `semantics_version`: **0.2.4 → 0.2.5**（検出・抽出の範囲が広がるため）。
  配布物の版（pyproject／`__version__`／`rust/Cargo.toml`）は 0.2.4 のまま
  （リリース時に別途上げる）。

## D-34. 空区切りの統一・深さの引き継ぎ・共有 DAG のメモ化（0.2.5）

台帳に残していた項目を消化した。

- **空区切りの統一**: 連結ノードの区切り入力に明示された値（空文字列を含む）を
  そのまま区切りとして採用する（Python・Rust 両方）。未指定（キーが無い）のときだけ
  既定値に落とす。JPS の名前付き区切りは従来どおり名前を解決し、空文字列は空区切り。
- **EncoderPorts の深さ**: Python の EncoderPorts 経路で深さを 0 に戻していたのを
  Rust と同じく `depth + 1` に揃えた。
- **共有 DAG のメモ化**: テキスト解決（ノード＋スロット）と条件付け解決
  （ノード＋スロット＋役割）にメモを入れ、共有 DAG の再評価を抑えた。メモは
  結果・消費したノード・サブツリーの高さを持ち、`深さ + 高さ <= 上限` のときだけ
  再利用する（深さ上限による切り捨ての意味論は変えない）。消費したノードの印も
  再生する。Python・Rust 両方。
- **strip テスト**: 末尾の U+3000・`\x0b` など非 JSON 空白のテストを Python・Rust
  双方に追加した。
- **inline_records の keyword**: 既知の keyword（None と振り分け対象のキー）以外は
  SystemExit にする（typo の検出）。
- **verification.md**: §9 の見出しを `（0.2.3〜0.2.4）` に揃え、0.2.5 の検証を §10 に追加。
- **版ゲート**: `pyproject.toml`・`rust/Cargo.toml` は TOML としてセクション
  （`[project]`／`[package]`）から読み、`__version__` と一致することを検査する。
  配布物の版は semantics_version と別系統であることを明記した。
- `semantics_version`: **0.2.4 → 0.2.5**（空区切りの扱いと深さの境界が変わる入力が
  あるため。D-33 と同じ版）。

## 決定済み（旧・未解決事項）

仕様書 §9「Phase 1 完了後の決定」で確定した。実装はこの決定に従う。

- **U-L6（決定）**: 結合・加工ノード（`ConditioningConcat` /
  `ImpactConcatConditionings` / `ConditioningCombine`）は、両入力が同じ役割に
  解決できる場合のみ採用し、入力順に連結する。実装は D-15。
  フィクスチャ: `comfyui-prompt-conditioning-concat`（実物・縮約）、
  `comfyui-prompt-impact-concat`（実物・縮約）、
  `comfyui-prompt-conditioning-combine`（合成）、
  `comfyui-prompt-conditioning-combine-mixed-role`（合成・拒否側）、
  `aimv-zeroed-combine-branch`（未解決入力）。
- **U-L7（決定）**: 複数フィールドエンコーダは D-3 の規則（1 つだけ／全部同一の
  ときだけ採用、異なれば未抽出＋`unconnected_texts`）を仕様として確定。実装変更なし。
- **U-L8（決定）**: InvokeAI 旧 `sd-metadata` は今回対象外。実装は現状のまま
  維持する（`sd-metadata` レコードは振り分けに使わず、生成元としても判定しない。
  他に候補が無ければ `source=unknown`）。importer 仕様側でキー構成が確定したら
  追随する。
- **U-L9（決定）**: `provenance` は dict（`kind`／`reason`／`anchors`）を正とする。
  実装は D-1 のまま。
- **U-L10（決定 2026-12-08）**: 連結内の `text=""` エンコーダは "" として連結し、
  全部空のときだけ未抽出。実装は D-16。フィクスチャ:
  `comfyui-prompt-conditioning-concat-one-empty`（実物・縮約）、
  `comfyui-prompt-conditioning-concat-both-empty`（合成）。
- **U-L11（決定 2026-12-08）**: CR Combine Prompt／CR Text Concatenate の空パーツは
  区切り込みで連結し、未接続パーツがあるときだけ未抽出。実装は D-17。
- **U-L15（決定 2026-12-10）**: DPRandomGenerator は対応ノードにしない（D-23）。
- **U-L17（決定 2026-12-10）**: 空白は原文保持で確定（D-24）。
- **U-L16（決定 2026-12-10）**: aiMetaViewer への取り込みは部分的取り込み（D-26）。
- **U-L18（決定 2026-12-10）**: 未接続テキストは aiMetaViewer でも positive にしない（D-27）。
- **U-L19（決定 2026-12-10）**: フラット形式は二重実装のまま閉じる（D-28）。
- **U-L20（決定 2026-12-10）**: U-L6／U-L10／U-L11 は aiMetaViewer に取り込む
  （§4.3・フォールバックは個別判定）。実施は aiMetaViewer 側（D-29）。

## 未解決事項（残り）

1. **U-L6 の対象外ノード**（`ConditioningAverage` / `ConditioningMultiply` など）を
   どう扱うか。今回は決定内容どおり対象外のまま（未抽出）。
2. ~~CR Combine Prompt の空パーツ~~: U-L11（D-17）で決定済み。
3. **InvokeAI 旧 `sd-metadata`**（U-L8 で対象外）: importer 仕様側のキー確定待ち。
   importer は移行前まで独自実装を持っていたが、移行で落ちた（D-22 の所見）。
4. **キーワード `sui_image_params` 単体のレコード**: importer の旧経路。実物 0 件。
5. ~~`CR Text Concatenate` の UI 形式~~: U-L12（D-19）でウィジェット順を宣言して
   決定済み。なお実サンプル 36 ノードはいずれもアンカーの上流には無く、
   36 ページが未抽出なのは `DPRandomGenerator`（未対応ノード）が原因
   （`docs/verification.md` §7）。
6. **U-L6 の実運用分布**: 13,893 枚の層化抽出では結合ケース 109 件
   （抽出 58）。DB コーパスには 0 件。残る未抽出 51 件はすべて複数アンカー
   不一致（§4.3）で、U-L6 単独では改善しない。
