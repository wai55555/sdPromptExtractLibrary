# Phase 0 実サンプル棚卸し（生成元×ケース×有無）

- 対象仕様：`docs/prompt-extract-library-spec.md` v0.1（REQ-L1〜L14）
- 実施日：2026-12-07
- 目的：Phase 0 の完了条件（実サンプルの棚卸しとフィクスチャ集の初版）を、
  「どの実物が在って、どれが無いか」が後から追える形で残す。
- フィクスチャの正本は `fixtures/`（JSON 1件1ファイル、ファイル名＝ケース ID）。
  本書は「そのフィクスチャがどの実物から来たか」と「無い物は何か」の記録である。

## 0. 結論サマリ

| 項目 | 結果 |
|---|---|
| 走査した実画像（レコード列挙） | E: 配下の PNG 13,893 枚（層化抽出） |
| 走査した実画像（PNG 先頭 4KB のキー走査） | E: 配下の PNG 47,846 枚（`download` 配下の全 PNG） |
| レコード全文を採取した実画像 | 919 枚（ComfyUI 候補 558 枚＋フラット形式・その他）＋鍵走査のヒット 59 枚 |
| フィクスチャ件数 | 26 件（`fixtures/` の JSON。NovelAI 1／A1111 1／SwarmUI 1／InvokeAI 1／ComfyUI 22） |
| 生成元の実物 | NovelAI ○／A1111 ○／SwarmUI ○（実画像 57 枚）／InvokeAI ○（実画像 2 枚） |
| ComfyUI の必須ケース | prompt 形式 ○／workflow 形式のみ ○／parameters フォールバック ○／複数アンカー一致 ○／不一致 ○／未接続テキスト ○／SamplerCustom＋公式 guider ○ |
| 不足素材 | importer が出した txt サイドカー（ローカルに 1 つも無い）、`KSampler //Inspire` 等の未裏取りカスタムノード |
| semantics_version 初版 | **0.1.0**（`src/prompt_extract/version.py` と本書） |

## 1. 採取方法（再現手順）

1. E: 配下の PNG を層化抽出し（13,893 枚）、PNG のレコード（keyword／Source／本文）を
   fast_meta（`/mnt/c/github/checkImageMetadata`、v2.3.0）のライブラリ API で列挙した。
   列挙は作業用の一時ツール（`/tmp/metadump`、リポジトリ外）で行い、リポジトリには
   入れていない。
   さらに `E:\download\` 配下の PNG 47,846 枚を先頭 4KB のキー走査にかけ、
   `sui_image_params` / `invokeai_metadata` / `sd-metadata` を持つ画像を探した
   （ヒット 59 枚＝SwarmUI 57・InvokeAI 2）。
2. 生成元の候補がある画像（`prompt` / `workflow` / `parameters` / `Comment` /
   `UserComment` 等）919 枚についてレコード全文を採取し、本ライブラリの
   `extract()` に通してケースの有無を数えた。
3. ケースごとに 1 件を選び、`tools/fixture_manifest.json` に「どの画像の、どの
   レコードを、どう縮約したか」を書いて `tools/build_fixtures.py` で
   `fixtures/` を生成した。生成物は `--check` で再現検査できる。
4. 大きな workflow はアンカーから上流に辿れるノードだけ残して縮約した
   （`comfyui-workflow-parameters-fallback` のみ。他は原文のまま）。

注意：importer は fast_meta v2.1.0 を固定している。本棚卸しは手元の v2.3.0 で
レコード列挙だけを行った（pos/neg の判定は本ライブラリ側で行う）。レコードの
構造（keyword／Source／本文）は両者で同じ。

## 2. 生成元×ケース×有無

○=実物あり／△=実物はあるが条件付き／×=実物なし。

| 生成元 | ケース | 有無 | 実測件数（919 枚中／13,893 枚中） | フィクスチャ |
|---|---|---|---|---|
| NovelAI | Description ＋ Comment(uc) | ○ | 62 枚（全文採取分）／Comment 2,008 枚（抽出分） | `fixtures/novelai/novelai-description-with-uc.json` |
| A1111 | parameters の分割（Negative prompt / Steps） | ○ | 297 枚／1,713 枚 | `fixtures/a1111/a1111-parameters-split.json` |
| SwarmUI | `sui_image_params` | ○ | 57 枚（`E:\download\sankaku\` 配下）／層化抽出では 0 枚 | `fixtures/swarmui/swarmui-image-params.json` |
| InvokeAI | `invokeai_metadata` | ○ | 2 枚（`E:\download\sankaku\loli_ballerina\`）／層化抽出では 0 枚 | `fixtures/invokeai/invokeai-metadata.json` |
| ComfyUI | prompt（API 形式）で pos/neg が取れる | ○ | 329 枚／— | `comfyui-prompt-ksampler-literal.json` ほか |
| ComfyUI | prompt で取れない（未抽出） | ○ | 229 枚／— | `aimv-unknown-loader-unlabelled.json` ほか |
| ComfyUI | workflow 形式のみ（prompt 無し） | ○ | 2 枚／2 枚 | `comfyui-workflow-ksampler.json` |
| ComfyUI | parameters フォールバックが発火 | ○ | 4 枚（該当 17 枚のうち）／— | `comfyui-workflow-parameters-fallback.json` |
| ComfyUI | 複数アンカー一致 | ○ | 139 枚／— | `comfyui-prompt-multi-anchor-agree.json` |
| ComfyUI | 複数アンカー不一致 | ○ | 14 枚／— | `comfyui-prompt-multi-anchor-mismatch.json` |
| ComfyUI | 未接続テキスト（pos/neg は取れる） | ○ | 33 枚／— | `comfyui-prompt-unconnected-text.json` |
| ComfyUI | SamplerCustom＋公式 guider（CFGGuider） | ○ | 3 枚／— | `comfyui-prompt-samplercustom-cfgguider.json` |
| ComfyUI | SamplerCustom＋BasicGuider | △ | 実画像 0 枚 | `aimv-basicguider-single-conditioning.json`（aiMetaViewer 回帰テストの形。実画像は未取得） |
| ComfyUI | WAS Text Concatenate 経由の pos | ○ | 複数／— | `comfyui-prompt-text-concatenate.json` |
| ComfyUI | Efficiency Nodes（`KSampler (Efficient)`＋`Efficient Loader`） | ○ | 16〜22 枚 | `comfyui-prompt-efficiency-loader.json` |
| aiMetaViewer | 既存回帰フィクスチャ（`tests/metadata/`） | ○ | 11 件を取り込み | `fixtures/comfyui/aimv-*.json`（13 件＝上記 11 件＋LTX 2 件） |

「—」は、そのケースを数えるために全文採取をしていない（抽出サンプルでのみ判定）。

## 3. 実サンプルの採取元（フィクスチャごと）

| フィクスチャ | 採取元（実ファイル） |
|---|---|
| `novelai-description-with-uc` | `E:\pixiv_ai\[POKI (118145342)] 250930 Kanna Kamui(80p) (AI Generated)\01_20250930_184959.png` |
| `a1111-parameters-split` | `E:\pixiv_ai\AI練習帖 (62025033) pixiv\130283596_p0 - レイチェル =アルカード　営み.png` |
| `comfyui-prompt-ksampler-literal` | `E:\pixiv_ai\3\tamamea (51693474) pixiv\144228847_p21 - 【リクエスト】リーリエ拘束中出しレ●プ.png` |
| `comfyui-prompt-efficiency-loader` | `E:\pixiv_ai\4\yshxsp (84360718) pixiv\141188608_p1 - Untitled.png` |
| `comfyui-prompt-multi-anchor-agree` | `E:\pixiv_ai\4\ノゾミ (25869724) pixiv\145378859_p4 - テイルレッド.png` |
| `comfyui-prompt-multi-anchor-mismatch` | `E:\pixiv_ai\4\(-__-) (3900155) pixiv_\136461334_p80 - Pecorine.png` |
| `comfyui-prompt-unconnected-text` | `E:\pixiv_ai\3\tamamea (51693474) pixiv\147749229_p70 - かぐや様ヒロインズと・・・.png` |
| `comfyui-prompt-samplercustom-cfgguider` | `E:\ふたば\2025-11\1354453222\1758971789499.png` |
| `comfyui-prompt-text-concatenate` | `E:\pixiv_ai\!退避261017\貧乳スキー (114003) pixiv\139910195_p34 - またもやパンツテスト.png` |
| `comfyui-workflow-ksampler` | `E:\pixiv_ai\4\ノゾミ (25869724) pixiv\145378859_p4 - テイルレッド.png`（workflow チャンク） |
| `comfyui-workflow-parameters-fallback` | `E:\ふたば\2025-11\1360626911\1761131453900.png`（parameters ＋ workflow、workflow は縮約） |
| `invokeai-metadata` | `E:\download\sankaku\loli_ballerina\260106_0408_ 29fav 30score_juvenile_on_juvenile loli selfcest yuri athletic_leotard 9PMww4NAWMB.png` の `invokeai_metadata` |
| `swarmui-image-params` | `E:\download\sankaku\blindfold_loli_1girl\260921_0550_ 54fav 49score_original bdsm hetero loli barefoot Xbay6zq8BrG.png` の `parameters`（中身は `sui_image_params`） |
| `aimv-*` | aiMetaViewer `tests/metadata/fixtures/comfyui_prompt_fixtures.cjs` と `tests/metadata/comfyui_ltx_graphs.test.cjs` |

実画像そのものはリポジトリに入れていない。入れたのはメタデータのレコード本文と、
縮約した workflow だけである。

## 4. 不足素材（推測で埋めていないもの）

1. **importer が出した txt サイドカー**：`*_metadata.txt` を含め、ローカルに
   1 つも存在しなかった（importer 未実行の環境）。そのためフラット形式の
   レコードは、txt サイドカーと同じ内容を持つ **実画像のレコードを fast_meta で
   直接列挙**して作った。txt → レコード群の復元（利用側の仕事）は本ライブラリの
   範囲外なので、フィクスチャの入力は「レコード群」の形で持っている。
2. **SamplerCustom＋BasicGuider の実画像**：0 枚。表とコードは対応済みだが、
   実物フィクスチャは未作成。
3. **`KSampler //Inspire` / `KSampler Adv. (Efficient)` など未裏取りのカスタムノード**：
   実サンプルで `class_type` を確認できていないものは表に入れていない。該当する
   グラフは未抽出になり、`parameters` があればフォールバックする
   （`aimv-jps-efficient-loader.json` がその例）。
4. **仕様 §10 が参照する `prompt-extract-library-phase0-inventory.md`**：この
   ワークスペースには存在しなかった（Muse 側の資産）。本書が Phase 0 の棚卸しの
   正本を兼ねる。

## 5. 既知の限界（仕様どおりの結果）

- `ImpactConcatConditionings` / `ConditioningConcat` / `ConditioningCombine` は
  「条件付けの結合・加工」であり、1 本の pos/neg 文字列に決められないため未抽出に
  する（REQ-L10）。実サンプルでは `KSampler.positive` の 320 枚が
  `ImpactConcatConditionings`、112 枚が `ConditioningConcat` 経由であり、
  これらは未抽出側に落ちる。表に役割を与えるには仕様判断が要る（未解決事項）。
- 複数アンカーが一致しない画像（14 枚）は仕様どおり未抽出（§4.3）。
- `Efficient Loader` / `easy fullLoader` の出力スロット役割は、実プロンプトの
  結線（`positive`→slot1、`negative`→slot2）で裏取りした。それ以外のカスタム
  ローダーは未対応。

## 6. 検証（この棚卸し時点）

```
$ PYTHONPATH=src python3 -m prompt_extract conformance
OK   26/26 fixtures passed (semantics_version=0.1.0)

$ PYTHONPATH=src python3 -m unittest discover -s tests
Ran 97 tests ... OK
```
