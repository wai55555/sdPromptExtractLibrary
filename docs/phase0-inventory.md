# Phase 0 実サンプル棚卸し（生成元×ケース×有無）

- 対象仕様: `docs/prompt-extract-library-spec.md` v0.1（REQ-L1〜L14）
- 実施日: 2026-12-07
- 目的: 実サンプルの棚卸し（どの実物が在って、どれが無いか）と、Phase 1 の
  フィクスチャがどの実物から来たかを後から追える形で残す。
- フィクスチャの正本は `fixtures/`（JSON 1件1ファイル、ファイル名＝ケース ID）。
- 棚卸しの詳細版（探索範囲・件数の内訳）は
  `/mnt/c/github/prompt-extract-library/prompt-extract-library-phase0-inventory.md`。

## 0. 結論サマリ

| 項目 | 結果 |
|---|---|
| importer DB | `/mnt/c/tool/gallery-dl/story.db`（150 ギャラリー／35,631 ページ／2026-12-07 の 3 回取り込み） |
| txt サイドカー | **35,631 個**（画像と 1:1。DB `galleries.root_path` と対応） |
| 走査した実画像 | DB 35,631＋E: 層化抽出 13,893＋レコード全文 919＋キー走査 47,846＋268,373＋137,254 |
| フィクスチャ件数 | **49 件**（NovelAI 2／A1111 1／SwarmUI 1／InvokeAI 1／ComfyUI 38／jpeg-com 6） |
| 生成元の実物 | NovelAI ○（7,593 ページ）／A1111 ○（25,396）／SwarmUI ○（実画像 60）／InvokeAI ○（実画像 2） |
| ComfyUI の必須ケース | prompt ○／workflow のみ ○／parameters フォールバック ○／複数アンカー一致 ○・不一致 ○／未接続テキスト ○／SamplerCustom＋CFGGuider ○ |
| 未解決の実物 | DB 内の SamplerCustom・guider（0）／BasicGuider の実画像（0）／DB 内の ImpactConcatConditionings（0）／DB 内の workflow のみ（0） |
| semantics_version | 初版 **0.1.0**、現行 **0.2.5**（0.2.0 Phase 2 移行 → 0.2.1〜0.2.5 の追加。`src/prompt_extract/version.py` と本書） |

## 1. 採取方法（再現手順）

1. importer の DB（`/mnt/c/tool/gallery-dl/story.db`）を `mode=ro` で読み、
   150 ギャラリーの `root_path` から実フォルダを特定した（欠損 0）。
2. 各ページの実 txt サイドカー（`<stem>.txt`）から、見出し
   (`--- Stable Diffusion (A1111) ---` など) と本文を復元した。本文は
   「次の見出しの直前まで」で、ファイル末尾の 1 改行は writer が足したものなので
   落とす（これを残すと `prompt_hash` が 1 バイトずれる）。
3. 生成元の候補があるページを本ライブラリの `extract()` に通し、ケースの有無を数えた。
4. DB 外の素材（SwarmUI・InvokeAI・SamplerCustom・workflow のみ）は、E: 配下の
   PNG の先頭 4KB キー走査と、レコード全文採取（fast_meta v2.3.0 のライブラリ API）で
   見つけた。採取は作業用の一時ツール（`/tmp/metadump`、リポジトリ外）で行った。
5. フィクスチャは `tools/fixture_manifest.json` に「どの実物の、どのレコードを、
   どう縮約したか」を書き、`tools/build_fixtures.py` で生成する（`--check` で再現検査）。

注意: importer は fast_meta v2.1.0 を固定している。本棚卸しのレコード列挙は手元の
v2.3.0 で行った（pos/neg の判定は本ライブラリ側）。レコードの構造は両者で同じ。

## 2. 生成元×ケース×有無

○=実物あり／△=実物はあるが条件付き／×=実物なし。

### 2.1 フラット形式

| 生成元 | ケース | 有無 | 実測 | フィクスチャ |
|---|---|---|---|---|
| NovelAI | Description＋Comment(uc) | ○ | DB 7,593 ページ（gallery 23 の 55 ページで `uc` 確認） | `fixtures/novelai/novelai-description-with-uc.json` |
| A1111 | parameters の分割 | ○ | DB 25,396 ページ（gallery 72 ほか） | `fixtures/a1111/a1111-parameters-split.json` |
| SwarmUI | `sui_image_params` | ○ | 実画像 60（DB 外。sankaku 57＋gallery-dl 3） | `fixtures/swarmui/swarmui-image-params.json` |
| InvokeAI | `invokeai_metadata` | ○ | 実画像 2（DB 外） | `fixtures/invokeai/invokeai-metadata.json` |

### 2.2 ComfyUI

| ケース | 有無 | 実測 | フィクスチャ |
|---|---|---|---|
| prompt（API 形式） | ○ | DB 2,801 ページ | `comfyui-prompt-ksampler-literal.json` ほか |
| workflow（UI 形式） | ○ | DB 2,746 ページ | `comfyui-workflow-ksampler.json` ほか |
| workflow のみ（prompt 無し） | ○（DB 外） | DB 内 0／DB 外 2 枚 | `comfyui-workflow-ksampler.json`（pixiv）、`comfyui-workflow-parameters-fallback.json`（ふたば） |
| parameters フォールバック | ○ | DB 1,237 ページ（グラフ＋A1111 併存） | `comfyui-prompt-parameters-fallback.json`、`comfyui-workflow-parameters-fallback.json` |
| 複数アンカー一致 | ○ | DB 110 ページ（KSampler 系 2 個。全アンカー種別で 177 ページ中 110） | `comfyui-prompt-multi-anchor-agree.json` |
| 複数アンカー不一致 | ○ | DB 62 ページ（すべて片方未解決）＋DB 外 1 枚（両方解決済みで不一致） | `comfyui-prompt-multi-anchor-unresolved.json`、`comfyui-prompt-multi-anchor-mismatch.json` |
| 未接続テキスト | ○ | DB 外で確認（pixiv） | `comfyui-prompt-unconnected-text.json` |
| SamplerCustom＋CFGGuider | ○（DB 外） | DB 内 0／DB 外 3 枚 | `comfyui-prompt-samplercustom-cfgguider.json` |
| SamplerCustom＋BasicGuider | △ | **実画像 0**（aiMetaViewer 回帰テストの縮約形のみ） | `aimv-basicguider-single-conditioning.json` |
| Efficiency Nodes（`KSampler (Efficient)`＋`Efficient Loader`） | ○ | DB 620 ページ | `comfyui-prompt-efficiency-loader.json`、`comfyui-prompt-cr-combine-prompt.json` |
| `KSampler //Inspire` | ○ | DB 1,022 ページ（1,109 ノード） | `comfyui-prompt-ksampler-inspire.json`、`aimv-jps-efficient-loader.json` |
| `CR Combine Prompt`＋`WeiLinComfyUIPromptAllInOneNeg` | ○ | DB 552 ページ（全ページ同形） | `comfyui-prompt-cr-combine-prompt.json` |
| JPS 連結（Text Prompt／Text Concatenate (JPS)） | ○ | DB 1,451 ページ | `comfyui-prompt-ksampler-inspire.json`、`aimv-jps-efficient-loader.json` |
| WAS Text Concatenate | ○ | DB 外（pixiv） | `comfyui-prompt-text-concatenate.json` |
| 大きな workflow（>100KB） | ○ | DB 1,288 件（最大 426,426B）＋DB 外 890,948B | 縮約して `comfyui-workflow-parameters-fallback.json` に収録 |
| 条件付けの結合（`ConditioningConcat`／`ImpactConcatConditionings`／`ConditioningCombine`） | ○（DB 外） | DB 内 0／DB 外 109 件（13,893 枚の層化抽出。pixiv_ai 17・download 92） | `comfyui-prompt-conditioning-concat.json`、`comfyui-prompt-impact-concat.json`、`comfyui-prompt-conditioning-combine.json`、`...-one-empty.json`、`...-both-empty.json` ほか（U-L6／U-L10） |
| aiMetaViewer 既存回帰 | ○ | 10 縮約グラフ＋9 テストの inline グラフ | `fixtures/comfyui/aimv-*.json`（13 件） |

## 3. 実サンプルの採取元（フィクスチャごと）

| フィクスチャ | 採取元 |
|---|---|
| `novelai-description-with-uc` | DB gallery 23 `novelai_img/01_015.txt`（`NovelAI [Prompt]`＋`NovelAI [Settings]`） |
| `a1111-parameters-split` | DB gallery 72 `webui_img/0001_Celia_1.txt` |
| `comfyui-prompt-ksampler-literal` | DB gallery 1 `comfyui_img/01_1.txt` |
| `comfyui-prompt-multi-anchor-agree` | DB gallery 5 `comfyui_img/02_ComfyUI_06043_.txt` |
| `comfyui-prompt-multi-anchor-unresolved` | DB gallery 12 `comfyui_img/006_a005.txt` |
| `comfyui-prompt-parameters-fallback` | DB gallery 7 `comfyui_img/009_1_2_6.txt` |
| `comfyui-prompt-cr-combine-prompt` | DB gallery 8 `comfyui_img/001_ComfyUI_18113_.txt` |
| `comfyui-prompt-ksampler-inspire` | DB gallery 11 `comfyui_img/a1_1_1.txt` |
| `comfyui-prompt-multi-anchor-mismatch` | `E:\pixiv_ai\4\(-__-) (3900155) pixiv_\136461334_p80 - Pecorine.png` の prompt |
| `comfyui-prompt-efficiency-loader` | `E:\pixiv_ai\4\yshxsp (84360718) pixiv\141188608_p1 - Untitled.png` の prompt |
| `comfyui-prompt-unconnected-text` | `E:\pixiv_ai\3\tamamea (51693474) pixiv\147749229_p70 - かぐや様ヒロインズと・・・.png` の prompt |
| `comfyui-prompt-samplercustom-cfgguider` | `E:\ふたば\2025-11\1354453222\1758971789499.png` の prompt |
| `comfyui-prompt-text-concatenate` | `E:\pixiv_ai\!退避261017\貧乳スキー (114003) pixiv\139910195_p34 - またもやパンツテスト.png` の prompt |
| `comfyui-workflow-ksampler` | `E:\pixiv_ai\4\ノゾミ (25869724) pixiv\145378859_p4 - テイルレッド.png` の workflow（prompt を除いた記録） |
| `comfyui-workflow-parameters-fallback` | `E:\ふたば\2025-11\1360626911\1761131453900.png` の parameters＋workflow（workflow は縮約） |
| `swarmui-image-params` | `E:\download\sankaku\blindfold_loli_1girl\260921_0550_ 54fav 49score_original bdsm hetero loli barefoot Xbay6zq8BrG.png` の parameters |
| `invokeai-metadata` | `E:\download\sankaku\loli_ballerina\260106_0408_ 29fav 30score_juvenile_on_juvenile loli selfcest yuri athletic_leotard 9PMww4NAWMB.png` の invokeai_metadata |
| `comfyui-prompt-conditioning-concat` | `E:\pixiv_ai\1\Deo0409 Mk-II (111302501) pixiv\143978237_p2 - 櫻木真乃生誕祭.png` の prompt（アンカー 1 本の上流に縮約） |
| `comfyui-prompt-impact-concat` | `E:\pixiv_ai\test\140075745_p46 - [R-18][お題箱品]高町なのは.png` の prompt（アンカー 1 本の上流に縮約） |
| `comfyui-prompt-conditioning-combine` | 合成（U-L6 の採用側。実コーパスに Combine がアンカーへ直結する実例が無い） |
| `comfyui-prompt-conditioning-combine-mixed-role` | 合成（U-L6 の拒否側。役割混在） |
| `aimv-zeroed-combine-branch` | aiMetaViewer `tests/metadata/comfyui_parser_bounds.test.cjs`（未解決入力の Combine） |
| `comfyui-prompt-conditioning-concat-one-empty` | `E:\pixiv_ai\1\Deo0409 Mk-II (111302501) pixiv\142200110_p4 - 坂柳有栖生誕祭.png` の prompt（アンカー 1 本に縮約。U-L10 の片方空） |
| `comfyui-prompt-conditioning-concat-both-empty` | 合成（U-L10 の両方空＝未抽出） |
| `aimv-*` | aiMetaViewer `tests/metadata/fixtures/comfyui_prompt_fixtures.cjs` と `tests/metadata/*.test.cjs` の inline グラフ |

実画像そのものはリポジトリに入れていない。入れたのはメタデータのレコード本文と、
縮約した workflow だけである。DB サイドカー由来のフィクスチャは
`tools/build_fixtures.py` が DB を読み取り専用で開いて再生成する。

## 4. 不足素材（推測で埋めていないもの）

1. **DB と対応の取れる SwarmUI／InvokeAI の実物**：DB 内 0。DB 外の実画像で代替。
2. **DB 内の workflow のみ画像**：DB 内 0。DB 外 2 枚で代替。
3. **DB 内の SamplerCustom／guider**：DB 内 0。DB 外 3 枚（CFGGuider）で代替。
4. **BasicGuider の実画像**：全探索で 0。aiMetaViewer の回帰テストの縮約グラフで
   経路だけ固定しており、**実物での検証は不可**（プロンプトを持つ
   `MiniMaxH3ImageToVideo` 等の上流ノードも表に入れていない）。
5. **DB 内の ImpactConcatConditionings**：DB 内 0（DB 外 17 件）。表の対象外のため
   フィクスチャ化していない。
6. **DB 内の「全員解決済みで不一致」の複数アンカー**：DB 内 0（62 件はすべて
   片方未解決）。DB 外の 1 枚で代替。
7. **DB 外の fast_meta 形式 txt サイドカー**：DB の 35,631 件のみ。
8. **aiMetaViewer の「大きな実ワークフロー JSON」単体ファイル**：存在しない。
   サイドカー（最大 426KB）と実画像の workflow チャンク（890,948B）で代替。
9. **仕様 §10 が参照する Muse 側の棚卸し doc**：ワークスペースに無い。本書と
   外部の棚卸し doc が兼ねる。

## 5. 合成で代替できる範囲／実物でなければ検証できない範囲

### 合成フィクスチャで代替できる

- ノード意味論の分岐（連結・中継・結合・外部・Wildcard・guider の派生形）。
- 異常系（壊れた JSON、NaN を含む JSON、空文字列、循環リンク）。
- 出力スロットの pos/neg 取り違え検査。
- BasicGuider の経路（実画像が無いため縮約グラフのみ）。
- UI 形式のウィジェット位置対応の境界。

### 実物でなければ検証できない

- 生成元の判定（NovelAI／A1111／SwarmUI／InvokeAI の取り違え、優先順位）。
- `prompt_hash` の一致（importer DB の `pages.prompt_hash` との突き合わせ）。
- 実運用のノード分布に対する取りこぼし率。
- 巨大 workflow の性能・上限（426KB／890KB 級）。
- txt → レコード群の復元（見出し・本文の実際の並び、末尾改行の扱い）。
- 部分抽出の実例（NovelAI の `uc`、InvokeAI の空 negative など）。

## 6. 実装カバレッジ（DB コーパス 2,801 ページでの実測）

| 結果 | ページ数 |
|---|---|
| グラフ（prompt）から抽出 | 1,020 |
| グラフ（workflow のみ）から抽出 | 17 |
| `parameters` フォールバックで抽出 | 1,237 |
| 未抽出（`reason=no_text`） | 527 |

- DB が保持する `prompt_hash` 33,183 件のうち **33,183 件が本実装の pos/neg と
  完全一致**（`docs/verification.md`）。フォールバック経路も importer と同じ本文になる。
- 未抽出の内訳: コアの KSampler を持たないページ 21、アンカーの本文が
  `ShowText`／未対応ノード経由で解決できないページ 506。
- `ImpactConcatConditionings`・`ConditioningConcat`・`ConditioningCombine` は
  U-L6 の規則（両入力が同じ役割に解決できれば入力順に連結）で採用する。
  DB コーパスには 0 件のため、この規則の実測は DB 外の縮約 2 件と合成 2 件で行う。

## 7. 検証コマンド

```bash
PYTHONPATH=src python3 -m prompt_extract conformance     # フィクスチャ適合
PYTHONPATH=src python3 -m unittest discover -s tests      # 単体テスト
python3 tools/build_fixtures.py --check                  # フィクスチャの再現性
```
