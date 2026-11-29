# Changelog

このプロジェクトの主な変更を記録します。
形式は [Keep a Changelog](https://keepachangelog.com/ja/1.1.0/) に準拠し、
バージョニングは [Semantic Versioning](https://semver.org/lang/ja/) に従います。

## [Unreleased]

## [0.1.0] - 2026-11-29

初回リリース。

### Added

- ネットワークの「つながらない」を4段階で順にチェックする診断機能
  1. **リンク** — 端末に有効なIPアドレスが付いているか（169.254.x.x（APIPA）のみの場合はDHCP失敗と判定）
  2. **ゲートウェイ** — デフォルトゲートウェイへ ping が通るか
  3. **DNS** — example.com の名前解決ができるか
  4. **外部到達性** — HTTPS で example.com へ到達できるか
- 各段階の結果の組み合わせから、どこで詰まっているかの所見を日本語で提示
- 実行できない段階はごまかさず「未確認」と表示
- `--json` オプション（機械可読なJSON出力）
- `--timeout` オプション（各段階のタイムアウト秒、既定: 5）
- `--version` オプション
- 終了コード: `0` = 全段OK / `1` = 一部失敗 / `2` = 実行不能
- ユニットテスト24件（`tests/run_tests.py`）

### Notes

- 読み取り専用。設定変更は一切しません。
- Python 標準ライブラリのみ、単一ファイル（`netdiag.py`）。外部依存なし。
- Linux / Termux / macOS / Windows 対応。

[Unreleased]: https://github.com/dgtlchika/netdiag/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/dgtlchika/netdiag/releases/tag/v0.1.0
