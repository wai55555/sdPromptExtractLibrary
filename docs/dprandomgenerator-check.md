# DPRandomGenerator の実サンプル確認（36 ページ未抽出の主因）

- 作成日: 2026-12-08
- 目的: DPRandomGenerator について、実サンプルで次の 2 点だけを確認する（対応ノード化はしない）。
  1. DPRandomGenerator の出力が CLIPTextEncode の text 入力へつながっているか（pos／neg／両方）
  2. `save_to_metadata` が Yes か（Yes／No／未設定／不明）、Yes のとき `dynamicprompts` エントリが残るか
- 確認のみ。実装・仕様・フィクスチャは変更していない。DB は読み取り専用で開いた
  （mtime `2026-12-07 14:12:35` は不変）。

## 1. 対象 36 ページの特定方法

1. importer DB（`/mnt/c/tool/gallery-dl/story.db`、`mode=ro`）の 150 ギャラリーを列挙し、
   各ページの実 txt サイドカーを読む。
2. サイドカーの `workflow` セクションに `CR Text Concatenate` を含むページを抽出した。
   結果は **36 ページ**（すべて gallery 18 = `…\comfyui_img`）。
3. この 36 ページを本ライブラリ（semantics_version 0.2.1）で抽出し、**36/36 が
   `unextracted`（`kind=comfyui.workflow`, `reason=no_text`）** であることを確認した。
4. §8 実測との関係: §8 実測の未抽出は「workflow 経由で未抽出 359 ページ」であり、
   **36 という単位は §8 には無い**（U-L12 の dispatch で CR Text Concatenate の
   ページ数として数えたもの）。36 ページはすべて 359 ページの部分集合である。
   したがって「§8 の 36 ページ」と「CR Text Concatenate を含む 36 ページ」は同一の集合で、
   差分は無い（§8 側の数え方は 359 単位）。

## 2. (1) DPRandomGenerator と CLIPTextEncode の接続

36 ページすべてに DPRandomGenerator がある（計 36 ノード）。workflow のリンクを辿り、
DPRandomGenerator の出力が CLIPTextEncode の `text` 入力に到達するか、その
CLIPTextEncode がアンカーの positive／negative の上流にあるかを判定した。

| 区分 | ページ数 |
|---|---|
| CLIPTextEncode の text へつながっている | **36** |
| └ pos 側のアンカー経路 | **36** |
| └ neg 側のアンカー経路 | **0** |
| └ 両方 | **0** |
| つながっていない | **0** |

- 接続は**直接**（DPRandomGenerator の出力 → CLIPTextEncode の `text`）で、間に
  文字列ノードを挟むページは無かった（直接の接続先は全 36 で `CLIPTextEncode`）。
- 参考（接続の上流）: DPRandomGenerator の `text` 入力は 36/36 が**リンク**で、
  供給元は `String Literal (Image Saver)`。DPRandomGenerator の `widgets_values` の
  text は 36/36 が空文字列 `""` だった（テンプレートは String Literal 側にある）。
- 参考（neg 側）: アンカーの negative は 36/36 が `CLIPTextEncode` で、その `text` の
  供給元は `String Literal (Image Saver)`。neg 側に DPRandomGenerator は無い。

## 3. (2) `save_to_metadata` の設定

workflow の `widgets_values_named` と、prompt（API 形式）のノード inputs を確認した。

| 区分 | ページ数 |
|---|---|
| Yes | **0** |
| No | **0** |
| 未設定（ノードの入力に存在しない） | **36** |
| 不明 | **0** |

- 36 ノードの `widgets_values_named` はすべて
  `{text, seed, control_after_generate, autorefresh}` で、`save_to_metadata` は無い。
  サイドカー全文を文字列検索しても `save_to_metadata` は 0 件。
- ノードの版は `comfyui-dynamicprompts` の commit `3f2fff3…`（ノードの `properties.ver`）。
  この版の上流ソース（`nodes/sampler.py` の `DPAbstractSamplerNode.INPUT_TYPES`）は
  `text` / `seed` / `autorefresh` のみで、`save_to_metadata` は定義されていない。
- したがって 36 ページは「未設定」ではなく、**使用されたノードの版にその設定自体が無い**。
- `dynamicprompts` エントリ: 36 ページの prompt（API 形式）に `"dynamicprompts"` キーは
  **0 件**（文字列検索）。Yes のページが 0 のため、「Yes のときエントリが残るか」は
  実物では確認できない（実物なし）。

## 4. (1) と (2) の組み合わせ

| 組み合わせ | ページ数 |
|---|---|
| CLIPTextEncode（pos）につながる かつ `save_to_metadata=Yes` | **0** |
| CLIPTextEncode（pos）につながる かつ `save_to_metadata` 未設定 | **36** |
| つながっていない かつ Yes | 0 |
| つながっていない かつ 未設定 | 0 |

## 5. 確認できなかったこと

- `save_to_metadata=Yes` の実物が 0 件のため、「Yes のとき `dynamicprompts` エントリが
  メタデータに残る」ことは実物で確認できなかった（上流の仕様記述に基づく前提のみ）。
- prompt（API 形式）は 36 ページすべてが bare `NaN` を含み JSON として読めないため、
  API 形式のノード inputs は文字列検索で確認した（構造としては解析していない）。
  workflow 側は全件構造として解析できた。
- 36 ページが未抽出な理由は「DPRandomGenerator が未対応ノード」であることに加え、
  **pos 側は DPRandomGenerator の上流の `String Literal (Image Saver)` も未対応**、
  neg 側も `String Literal (Image Saver)` が未対応である。DPRandomGenerator だけを
  対応ノードにしても、これらのページは抽出済みにならない見込み（実測ではなく構造からの
  見込み。判断は本 dispatch では行わない）。

## 6. 再現方法（読み取り専用）

```
DB: /mnt/c/tool/gallery-dl/story.db（SQLITE_OPEN_READ_ONLY）
手順:
 1. galleries の root_path からサイドカー（<stem>.txt）を列挙
 2. workflow セクションに "CR Text Concatenate" を含むページを抽出（36 件）
 3. workflow の nodes/links を解析し、DPRandomGenerator の出力 → CLIPTextEncode.text の
    到達と、その CLIPTextEncode がアンカーの positive／negative の上流かを判定
 4. widgets_values_named（workflow）と prompt の文字列から save_to_metadata を確認
```

計測スクリプトはリポジトリに置いていない。実サンプルの外部送信は行っていない。

## 7. 未決（本 dispatch では決めない）

1. DPRandomGenerator を対応ノードとして追加するか、未抽出のままにするか
   （上流の `String Literal (Image Saver)` の扱いも含む）。
2. U-L6／U-L10／U-L11／§4.3／フォールバックを aiMetaViewer に取り込むかの最終判断。
3. 空白正規化（trim・改行除去）を維持するか原文保持にするか。
4. JS が未接続テキストも positive に列挙する挙動が意図かの確認。
5. キーワード `sui_image_params` 単体のレコード経路（実物 0 件）。
