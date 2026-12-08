# Phase 2 §8 移行前実測（importer DB と本ライブラリの抽出差）

- 作成日: 2026-12-08
- 対象仕様: `prompt-extract-library-spec.md` §8（意味論の版と移行）、§9（U-L3・U-L10）、§10（Phase 2）
- 実装: `/mnt/c/github/sdPromptExtractLibrary`、`semantics_version = 0.1.0`
  - 測定前の適合確認: `PYTHONPATH=src python3 -m prompt_extract conformance`
    → **OK 37/37 fixtures passed (semantics_version=0.1.0)**
- 測定のみ。実装・仕様・フィクスチャは変更していない。DB は読み取り専用で開き、
  測定前後で mtime が変わらないことを確認した（`2026-12-07 14:12:35`）。

## 1. 母数と比較する両端

| 項目 | 内容 |
|---|---|
| 母数 | importer DB `/mnt/c/tool/gallery-dl/story.db` の全 **35,631 ページ**（150 ギャラリー） |
| サイドカー欠損 | 0 |
| 現行（比較の左辺） | DB に格納済みの抽出結果: `pages.source` と `pages.prompt_hash`（`SHA-256(pos \|\| "\x00" \| neg)`）。`prompt_hash` が NULL のページは「未抽出」 |
| 移行先（右辺） | 本ライブラリの `extract()` を、実 txt サイドカーから復元したレコード群に対して実行した結果 |

レコード群の復元規則（Phase 1 の検証と同じ）:

- サイドカーの見出し `--- <label> ---` の次の行から、次の見出しの直前までを本文とする。
- ファイル末尾の 1 改行は writer が足したものなので落とす（残すと `prompt_hash` が
  1 バイトずれる）。
- 見出し →（Source, keyword）の対応:
  `Stable Diffusion (A1111)`→(PngText, parameters)、`NovelAI [Prompt]`→(PngText, Description)、
  `NovelAI [Settings]`→(PngText, Comment)、`EXIF UserComment`→(JpegExif, UserComment)、
  `EXIF ImageDescription`→(JpegExif, ImageDescription)、`prompt`／`workflow`→(PngText, 同名)、
  `Stealth PNG Info (Alpha) [stealth_pngcomp]`→(PngStealth, keyword なし)。

## 2. 結果（ページ単位）

| 区分 | ページ数 | 割合 |
|---|---|---|
| 変わらない（両端とも抽出済みで `prompt_hash` が一致） | **33,183** | 93.13% |
| 未抽出 → 抽出済み | **841** | 2.36% |
| 抽出済み → pos/neg の内容が変わる | **0** | 0.00% |
| 抽出済み → 未抽出 | **0** | 0.00% |
| 両端とも未抽出 | **1,607** | 4.51% |
| 合計 | 35,631 | 100% |

- 「内容が変わる」0 件・「未抽出に変わる」0 件であることは、`prompt_hash` の
  完全一致（33,183 件）で確認した。
- `prompt_hash` の異なり数: DB **11,215** 件／本実装 **11,593** 件（差 +378 は
  新規抽出 841 ページのうち既存と異なる本文の分）。

## 3. 変わるページ（841 件）の原因別内訳

| 原因 | ページ数 | 備考 |
|---|---|---|
| 複数アンカーが同一ペアに一致して採用（§4.3 の採用側） | **110** | 2 アンカーのページ。importer の従来規則は「複数サンプラーは未抽出」 |
| その他の辿り拡張（1 アンカーのページ） | **714** | 下記の機能を含むページ（重複カウント） |
| └ `CR Combine Prompt` を含む | 552 | すべて DB gallery 8 |
| └ JPS 系（`Text Prompt (JPS)` / `Text Concatenate (JPS)`）を含む | 162 | gallery 11 ほか |
| └ `ImpactWildcardProcessor` を含む | 162 | 〃 |
| └ `Efficient Loader` / `KSampler (Efficient)` を含む | 714 | 上記と重複 |
| workflow 形式で抽出（prompt が JSON として読めない） | **17** | prompt に bare `NaN` を含み `serde_json`／本実装のどちらでも読めない。workflow 側で抽出 |
| parameters フォールバックによる新規抽出 | **0** | フォールバック 1,237 ページはすべて DB に同じ `prompt_hash` があり「変わらない」に含まれる |
| U-L6 結合ノードによる新規抽出 | **0** | DB コーパスに結合ノードを持つページが 0 件のため |
| U-L10 空エンコーダによる新規抽出 | **0** | 同上（結合ノードが 0 件） |

ギャラリー別（841 件の内訳）:

| gallery | ページ数 | 主な内容 |
|---|---|---|
| 8 | 552 | `CR Combine Prompt`＋`WeiLinComfyUIPromptAllInOneNeg`＋Efficient Loader |
| 11 | 162 | JPS 連結＋`ImpactWildcardProcessor`＋Efficient Loader |
| 5 | 71 | KSampler 2 個が同一ペア（複数アンカー一致） |
| 6 | 31 | 同上 |
| 17 | 15 | prompt が `NaN` で読めず workflow から抽出 |
| 19 | 7 | 複数アンカー一致 |
| 20 | 3 | 複数アンカー一致 |

アンカー数別（841 件）: 0 個 17（prompt が読めないページ）／1 個 714／2 個 110。

## 4. workflow 形式の別計（U-L3 の判断材料）

| 項目 | ページ数 | 内容 |
|---|---|---|
| workflow 形式**のみ**のページ（prompt のセクションが無い） | **0** | DB コーパスには存在しない（ComfyUI ページはすべて prompt を持つ） |
| うち DB 側で新規に抽出可能になるページ | **0** | 上記のため |
| うち抽出できないまま残るページ | **0** | 上記のため |
| （参考）workflow 形式**で抽出した**ページ | **17** | すべて prompt が bare `NaN` で読めないページ。DB は未抽出（`prompt_hash` NULL）→ 本実装で新規抽出 |
| （参考）workflow 形式を試したが抽出できないページ | **359** | prompt が読めず、workflow でも本文が解決できない（`reason=no_text`）。workflow のアンカーは取れるがテキストが未対応ノード経由 |

補足: DB 全体で `workflow` セクションを持つページは 2,746。うち prompt も持つページが
2,746 で、workflow のみのページは 0。

## 5. source（生成元）の変化

`prompt_hash` が同じでも `source` のラベルが変わるページがある（内容の変化ではない）。

| DB source → 本実装 source | ページ数 | 備考 |
|---|---|---|
| a1111 → a1111 | 24,157 | — |
| novelai → novelai | 7,593 | — |
| comfyui → comfyui | 1,565 | うち 376 は workflow を試行（17 抽出・359 未抽出） |
| a1111 → comfyui | 1,237 | 本実装の `parameters` フォールバック（`kind=comfyui.parameters_fallback`）。**`prompt_hash` は DB と一致**（本文は同じで、由来のラベルだけが変わる） |
| unknown → unknown | 1,077 | Stealth のみのページ（両端とも未抽出） |
| a1111 → unknown | 2 | A1111 セクションが生成パラメータ行のみ（`Steps:` だけ）で pos が無いページ。DB も未抽出（`prompt_hash` NULL） |

## 6. 両端とも未抽出の 1,607 ページ

| 内訳 | ページ数 |
|---|---|
| Stealth のみ（生成元判定は unknown、本文なし） | 1,077 |
| ComfyUI で workflow を試して本文が解決できない | 359 |
| ComfyUI で prompt を試して本文が解決できない | 168 |
| A1111 で pos が無い（パラメータ行のみ） | 2 |
| ComfyUI で prompt が JSON として読めず、workflow も無い | 1 |

## 7. 測定方法（再現）

```bash
# 1) 実装の版と適合を確認
cd /mnt/c/github/sdPromptExtractLibrary
PYTHONPATH=src python3 -m prompt_extract conformance      # OK 37/37 (0.1.0)

# 2) 測定（DB は読み取り専用。mtime は変わらない）
PYTHONPATH=src python3 tools/measure_section8.py --out /tmp/section8.json

# 3) DB の mtime を確認
stat -c '%y' /mnt/c/tool/gallery-dl/story.db
```

- 測定スクリプト: `tools/measure_section8.py`（本リポジトリ）。`src/` には触れていない。
- 比較条件: ページ単位。`prompt_hash` が両端に存在すれば一致/不一致、片方だけなら
  「未抽出→抽出」「抽出→未抽出」に分類。`pos` が NULL のときだけ未抽出とみなす。
- 実行時間: 約 1 分 35 秒（35,631 ページ）。

## 8. 未決（本測定では決めない）

以下は仕様判断が要るため、本ファイルでは数値のみを示し、扱いを決めていない。

1. `CR Combine Prompt`／`CR Text Concatenate` の空パーツ・未接続パーツの扱い
   （実装ソースは区切りを常に入れるが、本実装は空パーツを飛ばす。実コーパスでは
   空パーツ 0 件のため本測定の数値には影響しない）。
2. `CR Text Concatenate` の UI ウィジェット順が未宣言で 36 ページが未抽出
   （本測定では「両端とも未抽出」に含まれる。prompt が `NaN` のため workflow 評価）。
3. U-L6 の未抽出 51 件（13,893 枚の層化抽出側）の主因である複数アンカー不一致の扱い。
   DB コーパスには結合ノードが 0 件のため、本測定の数値には現れない。
4. InvokeAI 旧 `sd-metadata`（importer 仕様側のキー確定待ち。DB コーパスに該当なし）。

## 9. 数値の注意

- 本実装は `serde_json` と同じく bare `NaN`／`Infinity` を JSON として拒否する
  （decisions D-11）。このため prompt が読めないページの一部は workflow 側で評価される。
- `prompt_hash` は DB の保存値をそのまま比較に使った（再計算はしていない）。
- サイドカーからの復元は本文のバイト列を保つが、Stealth セクションは keyword を
  持たないため `PngStealth` レコードとして渡している（生成元の判定には影響しない）。
