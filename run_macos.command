#!/bin/zsh
# ダブルクリックで G-HADRON 動作確認 GUI を起動
cd "${0:A:h}"
[[ -x .venv/bin/python ]] || uv sync
exec .venv/bin/python -m ghadron_gui.app "$@"
