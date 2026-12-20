#!/usr/bin/env bash
# G-HADRON 動作確認 GUI の起動 (Ubuntu 22.04 以降 / ARM は 24.04 以降)
#   ./run_ubuntu.sh                  接続確認 → GUI
#   ./run_ubuntu.sh --check          接続確認のみ
#   ./run_ubuntu.sh --ip 192.168.144.25
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

check_only=0; ip=192.168.144.240; args=()
while (($#)); do
  case "$1" in
    --check) check_only=1 ;;
    --ip) ip="${2:?--ip requires an IP address}"; shift ;;
    *) args+=("$1") ;;
  esac
  shift
done

ask() { local a; read -r -p "$1 [y/N] " a || return 1; [[ "$a" == [yY]* ]]; }

# --- Qt の実行に必要なパッケージ ---
pkgs=(libegl1 libgl1 libxkbcommon0 libxkbcommon-x11-0 libdbus-1-3 libfontconfig1 libglib2.0-0
      libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-randr0 libxcb-render-util0
      libxcb-shape0 libxcb-xinerama0 libxcb-xkb1)
missing=()
installed() { [[ "$(dpkg-query -W -f='${Status}' "$1" 2>/dev/null)" == "install ok installed" ]]; }
for p in "${pkgs[@]}"; do
  # 24.04 では libglib2.0-0 が libglib2.0-0t64 に改名されている
  installed "$p" || installed "${p}t64" || missing+=("$p")
done
if ((${#missing[@]})); then
  echo "These packages are required: ${missing[*]}"
  ask "Install them with apt? (uses sudo)" || exit 1
  sudo apt-get update
  sudo apt-get install -y "${missing[@]}"
fi

# --- uv (Python と依存パッケージの管理) ---
export PATH="$HOME/.local/bin:$PATH"
if ! command -v uv >/dev/null; then
  echo "uv (the Python environment manager) was not found."
  ask "Install it from the official site (https://astral.sh/uv)?" || exit 1
  command -v curl >/dev/null || { sudo apt-get update; sudo apt-get install -y curl ca-certificates; }
  curl -LsSf https://astral.sh/uv/install.sh | sh
fi

# OS ごとに環境を分け、フォルダを Mac / Windows と共有しても壊れないようにする
export UV_PROJECT_ENVIRONMENT=.venv-linux
uv sync --frozen --no-dev

rc=0
.venv-linux/bin/python -m ghadron_gui.check --ip "$ip" || rc=$?
((check_only)) && exit "$rc"
if ((rc == 2)); then
  echo "Run ./network_ubuntu.sh to set the PC IP address."
  ask "Open the GUI anyway?" || exit "$rc"
fi
exec .venv-linux/bin/python -m ghadron_gui.app --ip "$ip" ${args[@]+"${args[@]}"}
