# 相互検証（既存実装との突き合わせ）

Phase 1 の出力が「意図した範囲でだけ既存実装と違う」ことを確かめるため、実画像の
レコードで既存実装と突き合わせた記録。仕様 §8 の「版の違いによる差」と
「バグによる差」を分けるための材料でもある。

## 1. フラット形式：sdStoryTriage の `triage.extract`（importer §6 の実装）との一致

`triage.extract.analyze` は importer 仕様 §6.1〜§6.3 の Python 実装である。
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

## 3. 実画像 980 枚でのロバスト性（REQ-L4）

全文採取した実画像 980 枚（パス重複を除く。ComfyUI・フラット形式・SwarmUI 57・
InvokeAI 2 を含む）を `extract()` に通した。

| 項目 | 結果 |
|---|---|
| 例外 | 0 件（壊れた JSON も未抽出として返る） |
| `status` と `pos` の整合 | 全件で `pos is None` ⇔ `unextracted` |
| 抽出済みの `neg` の型 | 全件 `str`（未取得は `""`） |
| 内訳 | a1111 298／comfyui 329／comfyui（未抽出）229／novelai 63／swarmui 57／invokeai 2／unknown 2 |

## 4. まとめ

- フラット形式は規範（importer §6）と一致する。
- ComfyUI の差は「本ライブラリのほうが広く辿る」「本ライブラリは推測しない」
  「正規化しない」の 3 点に由来し、いずれも仕様の意図と一致する。
- 既存実装が取れていて本ライブラリが取れない例は 0 件（取りこぼしの退行なし）。

## 再現方法

相互検証はリポジトリ外の一時スクリプトで行った（実画像とダンプはリポジトリに
入れない）。手順は `docs/phase0-inventory.md` §1 と同じ採取物を使う。

- triage 側：`sdStoryTriage` を `PYTHONPATH` に足し、`triage.extract.analyze` に
  `(Source, keyword, body)` を渡す（Source は `PngText` → `png_text` などに対応づける）。
- aiMetaViewer 側：`extension/comfyui_parser.js` の `summarize({prompt: graph})` に
  実画像の `prompt` チャンクを渡す。
