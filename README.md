# G-HADRON Test GUI

English | [日本語](README.ja.md)

A desktop tool for checking a Gremsy G-HADRON (gimbal with a HADRON 640R camera) connected directly to a PC over Ethernet. No autopilot is required.

It shows live video and device status, and lets you move the gimbal, take photos, record video and change device settings. It runs on macOS, Ubuntu and Windows.

![G-HADRON Test GUI: video and status on the left, gimbal and camera controls on the right](docs/screenshot.png)

*Screenshot taken with the simulated G-HADRON. The video is a test pattern.*

> This is an unofficial tool and is not affiliated with Gremsy.

## Safety

The GUI can move the gimbal and change settings stored on the device. Before enabling motion, secure the unit and keep hands and cables clear of its range of motion.

## Quick start

1. Connect the G-HADRON to the PC with Ethernet and power it on. It takes about a minute to respond.
2. [Set the PC's IP address](#pc-network-settings).
3. Start the GUI:

| OS | Start | Connection check only | Supported versions |
| --- | --- | --- | --- |
| macOS | Double-click `run_macos.command` | `uv run python -m ghadron_gui.check` | 14 or later |
| Ubuntu | `./run_ubuntu.sh` | `./run_ubuntu.sh --check` | x86_64: 22.04 or later; ARM: 24.04 or later |
| Windows | Double-click `run_windows.bat` | `run_windows.bat -Check` | 10 / 11 (64-bit) |

- The first run needs **Internet access** to download Python and the dependencies. Later runs work offline.
- On macOS, install [uv](https://docs.astral.sh/uv/getting-started/installation/) first. The Ubuntu and Windows scripts offer to install it, and the Ubuntu script also offers to install missing system packages.
- The default device IP is 192.168.144.240, or 192.168.144.25 for device software older than V3. To use another address:

  ```sh
  ./run_macos.command --ip 192.168.144.25
  ./run_ubuntu.sh --ip 192.168.144.25
  run_windows.bat -Ip 192.168.144.25
  ```

The connection check only reads from the device and never moves the gimbal. Its exit code is 0 if the gimbal, camera and payload all respond, 2 if the PC's IP address needs to be set, and 3 if any of them does not respond.

## PC network settings

The Ethernet adapter connected to the G-HADRON needs a static IP address in 192.168.144.x. These commands set it to 192.168.144.100. Do not select the adapter you use for Internet access.

| OS | Set | Revert |
| --- | --- | --- |
| macOS | `networksetup -setmanual "<service>" 192.168.144.100 255.255.255.0 ""` | `networksetup -setdhcp "<service>"` |
| Ubuntu | `./network_ubuntu.sh` | `./network_ubuntu.sh --undo` |
| Windows | `network_windows.bat` | `network_windows.bat -Undo` |

- **macOS:** find the service name with `networksetup -listallnetworkservices`.
- **Ubuntu:** requires NetworkManager. The script adds or removes its own `ghadron` connection and leaves your existing connections unchanged.
- **Windows:** asks for administrator rights. Reverting switches the adapter to DHCP, so if it had a static IP address, note it down first.

## Using the GUI

- **Status** shows the state of the links, attitude data, parameters, storage and video.
- **Gimbal** controls stay locked until you select *Enable motion*. The gimbal moves only while an arrow is held down. If it does not move, press *Motor ON*; the gimbal then moves to its home position.
- **Camera** has view, zoom, palette, photo, recording and IR correction (FFC) controls.
- **Settings** lists every parameter in the definition file served by the device. Changes are applied to the device immediately.
- **Recovery** helps when video shows *Connected, no data*. Try *Restart video app*, or power-cycle the device.

Run only one instance at a time. If two clients connect, telemetry and replies go missing.

### If the EO video flashes white

On the tested unit, the EO video sometimes brightened for an instant, several times a second. The cause is the auto exposure on the G-HADRON, not this GUI's display or the connection. Setting *Settings* → *EO camera* → *Exposure Lock* to On stops it.

While the lock is on, exposure does not follow changes in light. If the picture is too bright or too dark, turn the lock off, wait for the brightness to settle, then turn it back on.

## Tested with

| Item | Status |
| --- | --- |
| Device | Software package v307.59.24, gimbal firmware 7.8.3 |
| macOS | Tested with a real G-HADRON |
| Ubuntu 22.04 (x86_64), 24.04 (ARM) | Tested in containers with a simulated G-HADRON; not yet with a real one |
| Windows | Scripts checked by static analysis and with stubbed commands; not yet run on Windows |

## Protocol

| Purpose | Address |
| --- | --- |
| MAVLink 2 | UDP 14566 (component IDs: gimbal 154, camera 101, payload 26) |
| Video | `rtsp://<IP>:8554/payload` (`/ghadron` did not work on the tested unit) |
| Web UI | `http://<IP>:8000` |
| Camera definition | `http://<IP>:9000/camera_def-ghadron.xml` |

## Development

The tests run against a simulated G-HADRON, so no hardware is needed or moved.

```sh
uv run pytest
uv run python -m tests.sim                                        # start the simulator
uv run python -m ghadron_gui.app --ip 127.0.0.1 --no-video        # connect to it from another terminal
```

## References

These sources were used to write this program.

**Gremsy documentation**

- [G-HADRON documentation](https://docs.gremsy.com/tiny-gimbal/g-hadron)
- [Specification](https://docs.gremsy.com/tiny-gimbal/g-hadron/getting-started/specification)
- [Connection diagram](https://docs.gremsy.com/tiny-gimbal/g-hadron/getting-started/connection-diagram)
- [Ethernet telemetry and payload control](https://docs.gremsy.com/tiny-gimbal/g-hadron/ethernet-telemetry-payload-control)
- [Ethernet video streaming](https://docs.gremsy.com/tiny-gimbal/g-hadron/q-ground-control-setup/ii.-ethernet-video-streaming)
- [Gremsy PayloadSDK](https://docs.gremsy.com/tiny-gimbal/g-hadron/gremsy-payloadsdk)
- [Payload web server](https://docs.gremsy.com/tiny-gimbal/g-hadron/payload-web-server)
- [Gimbal device settings](https://docs.gremsy.com/tiny-gimbal/g-hadron/gimbal-device-setting)
- [Troubleshooting](https://docs.gremsy.com/tiny-gimbal/g-hadron/troubleshooting)
- [MAVLink command list v2.1.0](https://docs.gremsy.com/payloads/general/gremsy-payload-sdk/mavlink-command-list-v2.1.0)

**Gremsy source code and releases**

- [Gremsy/PayloadSdk (`payloadsdk_v3` branch)](https://github.com/Gremsy/PayloadSdk/tree/payloadsdk_v3): ports, component IDs, camera and gimbal commands, telemetry indexes
- [Gremsy/gSDK](https://github.com/Gremsy/gSDK): motor ON sequence and joint angle order
- [Gremsy/MB1-U20-PayloadSoftwareV3](https://github.com/Gremsy/MB1-U20-PayloadSoftwareV3): device software releases

**Libraries and tools**

- [PySide6](https://doc.qt.io/qtforpython-6/) (LGPL-3.0 / GPL)
- [pymavlink](https://github.com/ArduPilot/pymavlink) (LGPL-3.0)
- [PyAV](https://github.com/PyAV-Org/PyAV) (BSD-3-Clause)
- [NumPy](https://github.com/numpy/numpy) (BSD-3-Clause and others)
- [uv](https://docs.astral.sh/uv/): Python environment manager

## License

Copyright (C) 2026 todateman

This program is licensed under the [GNU General Public License v3.0](LICENSE) (GPL-3.0-only). Parts of it follow the behavior and definitions of Gremsy's PayloadSdk and gSDK, which are also distributed under GPL v3. It comes with no warranty.

The dependencies are not included in this repository; they are downloaded during setup under their own licenses.
