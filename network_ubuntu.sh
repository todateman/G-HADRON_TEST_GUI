#!/usr/bin/env bash
# G-HADRON をつないだ有線アダプタに固定 IP を設定する (NetworkManager 用)
#   ./network_ubuntu.sh           アダプタを選んで設定
#   ./network_ubuntu.sh --undo    元に戻す
# 既存の接続設定は書き換えず、専用の接続 "ghadron" を追加・削除するだけ。
set -euo pipefail
NAME=ghadron; ADDR="${GHADRON_PC_IP:-192.168.144.100}/24"

command -v nmcli >/dev/null || {
  echo "NetworkManager (nmcli) was not found. For a temporary setting, run:"
  echo "  sudo ip addr add $ADDR dev <adapter>"
  exit 1
}

if [[ "${1:-}" == --undo ]]; then
  sudo nmcli connection delete "$NAME"
  echo "Reverted."
  exit 0
fi

mapfile -t devs < <(nmcli -t -f DEVICE,TYPE device | awk -F: '$2=="ethernet"{print $1}')
((${#devs[@]})) || { echo "No wired adapter found."; exit 1; }
echo "Select the wired adapter connected to the G-HADRON (not the one used for Internet access):"
for i in "${!devs[@]}"; do
  d=${devs[$i]}
  link=$(cat "/sys/class/net/$d/carrier" 2>/dev/null || echo 0)
  ip=$(ip -4 -o addr show "$d" | awk '{print $4}' | paste -sd, -)
  echo "  $((i + 1))) $d  cable: $([[ $link == 1 ]] && echo connected || echo disconnected)  IP: ${ip:-none}"
done
read -r -p "Number: " n
[[ "$n" =~ ^[0-9]+$ ]] && ((n >= 1 && n <= ${#devs[@]})) || { echo "Cancelled."; exit 1; }
dev=${devs[$((n - 1))]}
if [[ " $(ip -4 route show default) " == *" dev $dev "* ]]; then
  read -r -p "$dev is used for Internet access. Change it anyway? [y/N] " a
  [[ "$a" == [yY]* ]] || { echo "Cancelled."; exit 1; }
fi

if nmcli connection show "$NAME" >/dev/null 2>&1; then sudo nmcli connection delete "$NAME" >/dev/null; fi
sudo nmcli connection add type ethernet ifname "$dev" con-name "$NAME" \
  ipv4.method manual ipv4.addresses "$ADDR" ipv4.never-default yes ipv6.method link-local
sudo nmcli connection up "$NAME"
echo "$dev is now set to $ADDR. To revert: ./network_ubuntu.sh --undo"
