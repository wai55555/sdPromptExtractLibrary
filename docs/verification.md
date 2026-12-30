# 検証（verification）

意味論の正本は `docs/prompt-extract-library-spec.md` とフィクスチャ集である。ここでは
再現可能な検証方法と、その結果の要約を記す。

## 0. 再現方法

```bash
# Python: フィクスチャ適合（1 件でも不一致なら終了コード 1）
PYTHONPATH=src python3 -m prompt_extract conformance

# Python: 単体テスト
PYTHONPATH=src python3 -m unittest discover -s tests

# フィクスチャが manifest から再生成できることの確認
python3 tools/build_fixtures.py --check

# Rust: 同じフィクスチャ集に全件適合
cd rust && cargo test && cargo run --quiet -- conformance
```

実画像・実レコードの採取物はリポジトリに含めない。保存済みの抽出結果と比べる移行前後の
計測は `tools/measure_section8.py` に用意してあり、DB のパスとサイドカーのルート対応は
引数または環境変数で渡す（既定値は持たない）。

## 1. 適合と単体テスト（semantics_version 0.2.6）

| 項目 | 結果 |
|---|---|
| フィクスチャ件数 | 54 件（a1111 1／comfyui 42／invokeai 1／jpeg-com 6／novelai 2／swarmui 2） |
| Python 適合 | **OK 54/54（semantics_version=0.2.6）** |
| Rust 適合 | **OK 54/54（0.2.6）** |
| Python unittest | 全件 OK（1 skip なし。フィクスチャ再生成テストも実行） |
| `cargo test` | 単体・適合・JPEG COM・JSON 境界の全テスト OK |
| フィクスチャ再生成 | `build_fixtures.py --check` が OK |

## 2. 検証している境界と挙動

### 2.1 JSON の受理範囲（REQ-L4）

| 項目 | 結果 |
|---|---|
| 深いネストの JSON（10,000 段） | Python・Rust とも例外なしで未抽出（JpegComment 経路は source=unknown、ComfyUI の prompt 経路は source=comfyui） |
| パック形式フォールスルー | トップの prompt が空でもパック形式から pos/neg を抽出 |
| 非有限数（1e999）・単独サロゲート・`\x1c` 先頭・U+00A0/U+3000 先頭・末尾 NBSP/U+3000/`\x0b` | Python・Rust とも拒否 |
| graph 経路の末尾 NBSP・末尾 `\x1c` | Python・Rust とも拒否（source=comfyui、reason=unparsable） |
| 入れ子の深さ・整数範囲 | コンテナ 127 段まで受理（128 段で拒否）、f64 で有限な整数は受理（10^22）、10^400 は拒否 |
| 区切り入力の循環・未解決の区切り | 例外・abort なしで未抽出 |

### 2.2 ComfyUI 固有の境界

| 項目 | 結果 |
|---|---|
| 深さ上限（EncoderPorts 連鎖） | 65 段は解決、66 段は未抽出（Python・Rust 一致） |
| 共有 DAG（未解決の菱形 30 段・70 段） | 例外・時間増加なしで未抽出（メモ化。意味論は不変） |
| メモ化の検証 | Python はノード評価回数を数えるテスト、Rust は内部カウンタの単体テストで、深さ上限を超える共有 DAG でも評価回数が多項式に収まることを確認 |
| 空の区切り（JoinStrings／Text Concatenate (JPS)） | 明示された空文字列を区切りとして採用し、未指定は既定値に落とす（Python・Rust 一致） |
| 未解決の結合ノード・役割混在 | 未抽出になり、本文は `unconnected_texts` に残る |

### 2.3 JPEG COM と候補の振り分け

| 項目 | 結果 |
|---|---|
| JPEG COM 内 NovelAI 設定 JSON | source=novelai、pos/neg 抽出（`novelai.comment_uc` 等） |
| JPEG COM 内 ComfyUI prompt JSON | source=comfyui、pos/neg 抽出（`comfyui.prompt`） |
| JPEG COM 内 ComfyUI workflow JSON | source=comfyui、pos/neg 抽出（`comfyui.workflow`） |
| JPEG COM 内 SwarmUI JSON | source=swarmui、pos/neg 抽出（`swarmui.sui_image_params`） |
| 負例（汎用 JSON・壊れた JSON・通常テキスト・空の workflow JSON） | source=unknown または Description 採用、未抽出 |
| 上位候補の不成立時の下位候補 | NovelAI 設定 JSON の pair 不成立・ComfyUI 候補の抽出不成立のどちらでも、同じ本文の SwarmUI 候補を採用する |
| workflow 判定 | ノードらしい要素が無い `nodes`（空配列・非ノード要素）は workflow とみなさず、Description を遮断しない |

**実物の JPEG COM に ComfyUI / SwarmUI の JSON が入っている画像は確認していない
（実物未確認）。** これらのケースは合成フィクスチャのみで固定している（各フィクスチャの
`note` に明記）。JPEG COM の NovelAI 設定 JSON は実サンプルで抽出を確認済み。

## 3. フィクスチャの出所の区分

各フィクスチャの `origin` は次の区分のいずれかである：

- `real-sample (sidecar)` / `real-sample`: 実サンプルのメタデータ（必要に応じてアンカー経路へ縮約）
- `synthetic (ported)`: 既存実装の回帰ケースから移植した合成グラフ
- `synthetic`: 実サンプルの無いケースを固定する合成グラフ・合成レコード

実サンプルのプロンプト本文はフィクスチャに含まれるが、画像ファイル・私的なパス・採取元の
識別情報は含めない。
