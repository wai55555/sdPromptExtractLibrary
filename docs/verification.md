# 相互検証（既存実装との突き合わせ）

Phase 1 の出力が「意図した範囲でだけ既存実装と違う」ことを確かめるため、実画像の
レコードで既存実装と突き合わせた記録。仕様 §8 の「版の違いによる差」と
「バグによる差」を分けるための材料でもある。

## 0. importer DB の `prompt_hash` 全数一致（実物での最強の検証）

importer は取り込み時に `pages.prompt_hash`（`SHA-256(pos || "\x00" || neg)`）を
保存している。DB の実 txt サイドカーからレコード群を復元し、本ライブラリの
`extract()` の pos/neg で同じハッシュを計算して突き合わせた。

| 項目 | 結果 |
|---|---|
| 対象 | DB の `prompt_hash` が非 NULL のページ（150 ギャラリー） |
| 一致 | **33,183 / 33,183（100%）** |
| 本実装が未抽出なのに DB にハッシュがあるページ | 0 |
| 不一致 | 0 |

- 対象には NovelAI・A1111・ComfyUI の `parameters` フォールバック経路が含まれる。
- サイドカーの本文復元は「次の見出しの直前まで＋ファイル末尾の 1 改行を落とす」。
  末尾改行を残すと 510 ページでハッシュがずれる（復元側の注意点）。
- これにより、フラット形式の抽出規則（importer §6.1〜§6.3）と、フォールバックの
  本文が importer と**バイト単位で同じ**であることが実物で確認できた。

## 1. フラット形式：sdStoryTriage の `triage.extract`（importer §6 の実装）との一致

`triage.extract.analyze` は importer 仕様 §6.1〜§6.3 の Python 実装である。

注意: `sdStoryTriage` は本作業と並行して別プロセスが編集中のため、下表の数値は
本検証を実行した時点のスナップショットである（本リポジトリ側の判断材料としては
§0 の `prompt_hash` 全数一致のほうが強い）。
フラット形式（NovelAI / A1111 / SwarmUI / InvokeAI）は同じ規範なので、結果が
一致するはずである。

| 対象 | 一致 | 不一致 |
|---|---|---|
| フィクスチャにしたフラット形式の実画像 | 4 | 0 |
| 実画像 980 枚（パス重複を除いた全文採取分） | 870 | 110 |

980 枚の内訳（不一致の理由）：

| 種別 | 件数 | 理由 |
|---|---|---|
| 完全一致 | 870 | NovelAI・A1111・SwarmUI（実画像 57）・InvokeAI（実画像 2）を含む |
| 本ライブラリのみ抽出 | 103 | ComfyUI の辿りが広い（複数アンカー一致・中継ノード・テキストリンク・Workflow 形式）。仕様 §8 の想定どおりの差 |
| 同じ pos で neg だけ違う | 5 | importer 現行は neg が直接 CLIPTextEncode のときだけ取る。本ライブラリは中継・別エンコーダも辿る |
| pos も neg も違う | 2 | 本ライブラリが ComfyUI グラフで解決し、triage は同じ画像の `parameters` に落ちた（改行コードの差と、同じ内容の別経路） |
| triage のみ抽出 | 0 | **本ライブラリが既存実装より取りこぼす例は無かった** |

## 2. ComfyUI：aiMetaViewer の `comfyui_parser.summarize` との突き合わせ

aiMetaViewer は表示用に要約する（複数候補を列挙し、前後の空白を落とす）。
本ライブラリは 1 本の文字列を返す（REQ-L3：正規化しない）。差はその前提の範囲に
収まっているかを確認した。対象は実画像の `prompt` 60 枚。

| 種別 | 件数 | 内容 |
|---|---|---|
| pos が完全一致 | 35 | — |
| pos が空白だけ違う | 10 | aiMetaViewer が前後の空白を落とすため。本ライブラリは原文のまま（仕様どおり） |
| pos が違う（構造の違い） | 1 | テキスト連結ノードを aiMetaViewer は部品ごとに列挙し、本ライブラリは実際に符号化される 1 本に連結する |
| 本ライブラリのみ pos | 0 | — |
| aiMetaViewer のみ pos | 12 | aiMetaViewer のヒューリスティック（結合ノードの帰属、未裏取りノードの互換読み）による。本ライブラリは推測しない（REQ-L10） |
| pos/neg の入れ替わり | 0 | **役割の取り違えは検出されなかった** |

## 3. ロバスト性（REQ-L4）

### 3.1 DB コーパス 2,801 ページ（ComfyUI グラフを持つ実ページ）

| 項目 | 結果 |
|---|---|
| 例外 | 0 件 |
| グラフ（prompt）から抽出 | 1,020 |
| グラフ（workflow のみ）から抽出 | 17 |
| `parameters` フォールバック | 1,237 |
| 未抽出（`no_text`） | 527 |
| 未抽出の内訳 | アンカー無し 21／本文が解決できない 506 |

### 3.2 実画像 980 枚（レコード全文採取分）

全文採取した実画像 980 枚（パス重複を除く。ComfyUI・フラット形式・SwarmUI 57・
InvokeAI 2 を含む）を `extract()` に通した。

| 項目 | 結果 |
|---|---|
| 例外 | 0 件（壊れた JSON も未抽出として返る） |
| `status` と `pos` の整合 | 全件で `pos is None` ⇔ `unextracted` |
| 抽出済みの `neg` の型 | 全件 `str`（未取得は `""`） |
| 内訳 | a1111 298／comfyui 329／comfyui（未抽出）229／novelai 63／swarmui 57／invokeai 2／unknown 2 |

## 4. 結合ノード（U-L6）の実例確認

DB コーパスには `ConditioningConcat` / `ImpactConcatConditionings` /
`ConditioningCombine` が **0 件**だったため、DB 外の実画像を縮約して確認した。

| ケース | 元 | 確認内容 |
|---|---|---|
| ConditioningConcat（入れ子） | pixiv `143978237_p2`（アンカー 1 本に縮約、100→12 ノード） | pos 269 文字 = `conditioning_to` → `conditioning_from` の再帰連結と一致 |
| ImpactConcatConditionings（3 入力） | pixiv `140075745_p46`（同、109→10 ノード） | pos = conditioning1→2→3 の連結と一致（番号順） |
| 役割混在・未解決入力 | 合成（実例なし） | 未抽出になり、本文は `unconnected_texts` に残る |

`KSampler.positive` が結合ノードを指す実ページは DB 外に 320（ImpactConcat）＋
112（Concat）あるが、いずれも複数アンカー（17〜20 個）で全体としては
`anchor_mismatch` になる。1 本に縮約したうえで規則を確認した。

## 5. まとめ

- フラット形式は規範（importer §6）と一致する。
- ComfyUI の差は「本ライブラリのほうが広く辿る」「本ライブラリは推測しない」
  「正規化しない」の 3 点に由来し、いずれも仕様の意図と一致する。
- 既存実装が取れていて本ライブラリが取れない例は 0 件（取りこぼしの退行なし）。

## 6. Phase 2: Rust 実装と importer 移行の検証

| 項目 | 結果 |
|---|---|
| Rust 実装のフィクスチャ適合 | **OK 41/41（semantics_version=0.2.0）**（`rust/` の `cargo test` / `conformance`） |
| importer 移行後の DB 比較（`sdGalleryImporter/examples/verify_section8.rs`、読み取り専用） | 35,631 ページ: 変わらない **33,183**／未抽出→抽出 **841**／内容変化 **0**／未抽出への退行 **0**／両端未抽出 **1,607** |
| workflow 形式のみのページ | **0**（新規抽出も 0） |
| DB の mtime | 不変（`2026-12-07 14:12:35`） |

- 移行の内容: importer の `extract::analyze` は `prompt_extract::extract` を呼ぶだけになり、
  意味論はライブラリ（Rust）に一本化された。U-L3（workflow 形式のみの DB 側抽出）は
  `workflow` が候補に含まれることで有効になる。
- 所見: importer が持っていた InvokeAI 旧 `sd-metadata` とキーワード
  `sui_image_params` 単体の経路は、ライブラリの対象外（U-L8・§6.1）のため移行後に
  抽出されない。DB コーパスと 13,893 枚の層化抽出では該当 0 件（`docs/decisions.md` D-19）。

## 7. U-L12（CR Text Concatenate の連結順）の実サンプル確認

仕様 §9 の U-L12（`widgets_values` の配列順を連結順として採用）について、
実サンプルで順序の根拠を確認した（読み取り専用）。

| 項目 | 実測 |
|---|---|
| DB コーパスの `CR Text Concatenate` ノード | **36**（すべて gallery 18 の workflow） |
| ノードの入力形状 | 36/36 が `inputs` に `text1` → `text2` の順でリンクを持つ |
| `widgets_values` | 36/36 が `[""]`（`separator` のみ） |
| アンカーの上流に CR Text Concatenate を含むページ | **0**（36 ノードすべて対象外の枝） |
| E: の層化抽出 13,893 枚の `CR Text Concatenate` | **0** ノード |
| `text1`／`text2` をウィジェットとして保存した実物 | **0**（DB・13,893 枚とも。実物なし） |

順序の根拠:

- Comfyroll の実装ソース（`nodes/nodes_utils_text.py` の `CR_TextConcatenate`）は
  `INPUT_TYPES` で `text1` → `text2` → `separator` の順に宣言し、`text1`／`text2` は
  `forceInput: true`。したがって保存される `widgets_values` には `separator` だけが
  残り、実物の `[""]` はこの宣言順と一致する。
- 36 ページが未抽出なのは `CR Text Concatenate` の順序ではなく、アンカーの上流に
  `DPRandomGenerator`（本ライブラリ未対応のノード）があるため（`reason=no_text`）。
- U-L12 の実装（ウィジェット順の宣言）により、`text1`／`text2` がウィジェットとして
  保存された UI 形式のグラフは配列順で解決できる。実物が無いため、
  そのケースは合成フィクスチャ `comfyui-workflow-cr-text-concat-widget-order` で固定した。
- U-L12 の実装前後で DB コーパスの抽出結果は変わらない（§6 の 841/0/0 と同一）。

## 8. JPEG COM の NovelAI 設定 JSON 対応（0.2.2）

| 項目 | 結果 |
|---|---|
| Python 適合 | **OK 43/43（semantics_version=0.2.2）** |
| Rust 適合 | **OK 43/43（0.2.2）**、`cargo test` の JPEG COM テスト 7 件 OK |
| 実物確認（読み取りのみ） | NovelAI 分類フォルダ内の JPEG **30 件**すべてで pos/neg が抽出できた（ファイルの移動・変更なし） |
| 既存挙動 | NovelAI JSON でない COM（通常テキスト・他形式 JSON・A1111 形式）は従来どおり |

## 9. 堅牢化修正の検証（0.2.3〜0.2.4）

| 項目 | 結果 |
|---|---|
| Python 適合 | **OK 43/43（semantics_version=0.2.3）** |
| Rust 適合 | **OK 43/43（0.2.3）** |
| 深いネストの JSON（10,000 段） | Python・Rust とも例外なしで未抽出（JpegComment 経路は source=unknown、ComfyUI の prompt 経路は source=comfyui） |
| パック形式フォールスルー | トップの prompt が空でもパック形式から pos/neg を抽出 |
| JSON 境界（1e999・単独サロゲート・`\x1c` 先頭・U+00A0/U+3000 先頭・末尾 NBSP） | Python・Rust とも拒否（JpegComment 経路は source=unknown、ComfyUI の prompt 経路は source=comfyui で未抽出） |
| 入れ子の深さ・整数範囲 | コンテナ 127 段まで受理（128 段で拒否）、f64 で有限な整数は受理（10^22）、10^400 は拒否（Python・Rust とも） |
| 区切り入力の循環・未解決の区切り | 例外・abort なしで未抽出（Python・Rust とも） |

## 10. JPEG COM の JSON 横展開と評価の最適化（0.2.5）

| 項目 | 結果 |
|---|---|
| Python 適合 | **OK 49/49（semantics_version=0.2.5）** |
| Rust 適合 | **OK 49/49（0.2.5）** |
| JPEG COM 内 ComfyUI prompt JSON | source=comfyui、pos/neg 抽出（`comfyui.prompt`） |
| JPEG COM 内 ComfyUI workflow JSON | source=comfyui、pos/neg 抽出（`comfyui.workflow`） |
| JPEG COM 内 SwarmUI JSON | source=swarmui、pos/neg 抽出（`swarmui.sui_image_params`） |
| 負例（汎用 JSON・壊れた JSON・通常テキスト） | source=unknown、未抽出 |
| 空の区切り（JoinStrings／Text Concatenate (JPS)） | 明示された空文字列を区切りとして採用（Python・Rust 一致） |
| 共有 DAG（未解決の菱形 30 段） | 例外・時間増加なしで未抽出（メモ化。意味論は不変） |

実物の JPEG COM に ComfyUI/SwarmUI の JSON がある画像は確認していない（実物なし）。

## 再現方法

相互検証はリポジトリ外の一時スクリプトで行った（実画像とダンプはリポジトリに
入れない）。手順は `docs/phase0-inventory.md` §1 と同じ採取物を使う。

- triage 側：`sdStoryTriage` を `PYTHONPATH` に足し、`triage.extract.analyze` に
  `(Source, keyword, body)` を渡す（Source は `PngText` → `png_text` などに対応づける）。
- aiMetaViewer 側：`extension/comfyui_parser.js` の `summarize({prompt: graph})` に
  実画像の `prompt` チャンクを渡す。
