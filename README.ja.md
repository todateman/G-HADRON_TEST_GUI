# G-HADRON Test GUI

[English](README.md) | 日本語

Ethernet で PC に直結した Gremsy G-HADRON(HADRON 640R 搭載ジンバル)の動作を確認するデスクトップツールです。オートパイロットは不要です。

映像と状態の表示、ジンバルの操作、静止画の撮影、録画、設定の変更ができます。macOS、Ubuntu、Windows に対応しています。GUI の表示は英語です。

![G-HADRON Test GUI の画面。左に映像と状態、右にジンバルとカメラの操作](docs/screenshot.png)

*模擬 G-HADRON に接続した画面です。映像はテストパターンです。*

> 非公式のツールであり、Gremsy 社とは関係ありません。

## 安全上の注意

この GUI はジンバルを動かし、本体に保存された設定を変更できます。操作を許可する前に本体を固定し、手やケーブルが可動範囲に入らないようにしてください。

## 起動

1. G-HADRON と PC を Ethernet でつなぎ、電源を入れます。応答するまで 1 分ほどかかります。
2. [PC の IP アドレスを設定](#pc-側のネットワーク)します。
3. GUI を起動します。

| OS | 起動 | 接続確認だけ | 対応バージョン |
| --- | --- | --- | --- |
| macOS | `run_macos.command` をダブルクリック | `uv run python -m ghadron_gui.check` | 14 以降 |
| Ubuntu | `./run_ubuntu.sh` | `./run_ubuntu.sh --check` | x86_64 は 22.04 以降、ARM は 24.04 以降 |
| Windows | `run_windows.bat` をダブルクリック | `run_windows.bat -Check` | 10 / 11(64 ビット) |

- 初回は Python と依存パッケージをダウンロードするため、**インターネット接続が必要**です。2 回目以降は不要です。
- macOS では先に [uv](https://docs.astral.sh/uv/getting-started/installation/) を導入してください。Ubuntu と Windows のスクリプトは、uv がなければ確認してから導入します。Ubuntu では、足りないシステムパッケージも確認してから導入します。
- 本体の既定 IP は 192.168.144.240 です(本体ソフトウェア V3 未満は 192.168.144.25)。別の IP を使う場合は次のように指定します。

  ```sh
  ./run_macos.command --ip 192.168.144.25
  ./run_ubuntu.sh --ip 192.168.144.25
  run_windows.bat -Ip 192.168.144.25
  ```

接続確認は読み取りだけで、ジンバルは動きません。終了コードは、ジンバル・カメラ・ペイロードのすべてが応答すれば 0、PC の IP 設定が必要なら 2、応答しないものがあれば 3 です。

## PC 側のネットワーク

G-HADRON につないだ Ethernet アダプタに 192.168.144.x の固定 IP が必要です。次の操作で 192.168.144.100 を設定します。インターネット用のアダプタは選ばないでください。

| OS | 設定 | 元に戻す |
| --- | --- | --- |
| macOS | `networksetup -setmanual "<サービス名>" 192.168.144.100 255.255.255.0 ""` | `networksetup -setdhcp "<サービス名>"` |
| Ubuntu | `./network_ubuntu.sh` | `./network_ubuntu.sh --undo` |
| Windows | `network_windows.bat` | `network_windows.bat -Undo` |

- **macOS:** サービス名は `networksetup -listallnetworkservices` で確認できます。
- **Ubuntu:** NetworkManager が必要です。専用の接続 `ghadron` を追加・削除するだけで、既存の接続は変更しません。
- **Windows:** 管理者権限の確認が出ます。元に戻すと自動取得(DHCP)になるため、もともと固定 IP だった場合は控えておいてください。

## 使い方

- **Status(状態):** 通信、姿勢、設定、ストレージ、映像の状態を表示します。
- **Gimbal(ジンバル):** *Enable motion* を選ぶまで操作できません。矢印は押している間だけ動きます。動かないときは *Motor ON* を押します(ホーム位置へ動きます)。
- **Camera(カメラ):** 表示、ズーム、パレットの切り替え、撮影、録画、IR 補正(FFC)を行います。
- **Settings(詳細設定):** 本体が配信する定義ファイルの全項目を表示します。変更はすぐ本体に反映されます。
- **Recovery(復旧):** 映像が *Connected, no data* の場合に、*Restart video app* または電源の再投入を試します。

GUI は 1 つだけ起動してください。2 つ同時に接続すると、テレメトリや応答が欠けます。

### EO 映像が白くフラッシュする場合

確認した本体では、EO 映像が 1 秒に数回、一瞬だけ白く明るくなることがありました。原因は本体側の自動露出で、この GUI の表示や通信の問題ではありません。*Settings* → *EO camera* → *Exposure Lock* を On にすると止まります。

On の間は、明るさが変わっても露出が追従しません。映像が明るすぎる、または暗すぎる場合は、いったん Off に戻し、明るさが合ってから On にしてください。

## 動作確認の状況

| 対象 | 状況 |
| --- | --- |
| 本体 | Software Package v307.59.24、ジンバル FW 7.8.3 |
| macOS | 実物の G-HADRON で確認 |
| Ubuntu 22.04(x86_64)、24.04(ARM) | コンテナと模擬 G-HADRON で確認。実物とは未確認 |
| Windows | スクリプトの静的解析と、コマンドを模擬に置き換えた確認のみ。Windows 上では未実行 |

## 通信仕様

| 用途 | 宛先 |
| --- | --- |
| MAVLink 2 | UDP 14566(コンポーネント ID: ジンバル 154、カメラ 101、ペイロード 26) |
| 映像 | `rtsp://<IP>:8554/payload`(確認した本体では `/ghadron` は使えませんでした) |
| Web UI | `http://<IP>:8000` |
| カメラ定義 | `http://<IP>:9000/camera_def-ghadron.xml` |

## 開発

テストは模擬 G-HADRON に対して実行するため、実物は不要で、動くこともありません。

```sh
uv run pytest
uv run python -m tests.sim                                        # 模擬 G-HADRON を起動
uv run python -m ghadron_gui.app --ip 127.0.0.1 --no-video        # 別のターミナルから接続
```

## 参考資料

このプログラムの作成にあたり、次の資料を参考にしました。

**Gremsy のドキュメント**

- [G-HADRON ドキュメント](https://docs.gremsy.com/tiny-gimbal/g-hadron)
- [仕様](https://docs.gremsy.com/tiny-gimbal/g-hadron/getting-started/specification)
- [接続図](https://docs.gremsy.com/tiny-gimbal/g-hadron/getting-started/connection-diagram)
- [Ethernet でのテレメトリとペイロード制御](https://docs.gremsy.com/tiny-gimbal/g-hadron/ethernet-telemetry-payload-control)
- [Ethernet での映像配信](https://docs.gremsy.com/tiny-gimbal/g-hadron/q-ground-control-setup/ii.-ethernet-video-streaming)
- [Gremsy PayloadSDK](https://docs.gremsy.com/tiny-gimbal/g-hadron/gremsy-payloadsdk)
- [本体の Web サーバー](https://docs.gremsy.com/tiny-gimbal/g-hadron/payload-web-server)
- [ジンバルの設定](https://docs.gremsy.com/tiny-gimbal/g-hadron/gimbal-device-setting)
- [トラブルシューティング](https://docs.gremsy.com/tiny-gimbal/g-hadron/troubleshooting)
- [MAVLink コマンド一覧 v2.1.0](https://docs.gremsy.com/payloads/general/gremsy-payload-sdk/mavlink-command-list-v2.1.0)

**Gremsy のソースコードと配布物**

- [Gremsy/PayloadSdk(`payloadsdk_v3` ブランチ)](https://github.com/Gremsy/PayloadSdk/tree/payloadsdk_v3): ポート、コンポーネント ID、カメラとジンバルのコマンド、テレメトリ番号
- [Gremsy/gSDK](https://github.com/Gremsy/gSDK): モーター ON の手順、関節角の並び順
- [Gremsy/MB1-U20-PayloadSoftwareV3](https://github.com/Gremsy/MB1-U20-PayloadSoftwareV3): 本体ソフトウェアの配布元

**ライブラリとツール**

- [PySide6](https://doc.qt.io/qtforpython-6/)(LGPL-3.0 / GPL)
- [pymavlink](https://github.com/ArduPilot/pymavlink)(LGPL-3.0)
- [PyAV](https://github.com/PyAV-Org/PyAV)(BSD-3-Clause)
- [NumPy](https://github.com/numpy/numpy)(BSD-3-Clause ほか)
- [uv](https://docs.astral.sh/uv/): Python 環境の管理

## ライセンス

Copyright (C) 2026 todateman

このプログラムは [GNU General Public License v3.0](LICENSE)(GPL-3.0-only)で公開しています。一部の処理と定義は、同じく GPL v3 で配布されている Gremsy の PayloadSdk と gSDK に合わせています。無保証です。

依存ライブラリはこのリポジトリに含まれません。セットアップ時に、それぞれのライセンスのもとでダウンロードされます。
