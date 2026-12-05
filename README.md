<p align="center">
  <img src="docs/banner.svg" alt="Cosmos MIDI Kontrol: eight faders for power, four knobs for coolant, LEDs for heat" width="100%">
</p>

<p align="center">
  <a href="https://github.com/merlinlcb/CosmosMidiKontrol/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/merlinlcb/CosmosMidiKontrol?style=flat-square&color=38bdf8"></a>
  <a href="https://github.com/merlinlcb/CosmosMidiKontrol/actions/workflows/release.yml"><img alt="Build" src="https://img.shields.io/github/actions/workflow/status/merlinlcb/CosmosMidiKontrol/release.yml?style=flat-square"></a>
  <img alt="Windows, Linux, macOS" src="https://img.shields.io/badge/platform-Windows%20%7C%20Linux%20%7C%20macOS-475569?style=flat-square">
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-22c55e?style=flat-square"></a>
</p>

<p align="center">
  <b>Turn a Korg nanoKONTROL2 into a hands-on engineering console for <a href="https://artemisspaceshipbridge.com/">Artemis Cosmos</a>.</b><br>
  Faders for power, knobs for coolant, and LEDs that warn you when a system is overheating.
</p>

---

## Contents

- [Why](#why)
- [Download](#download)
- [Quick start](#quick-start)
- [The layout](#the-layout)
- [Settings](#settings)
- [Troubleshooting](#troubleshooting)
- [Running from source](#running-from-source)
- [How it works](#how-it-works)
- [Credits](#credits)

## Why

Engineering is the station where you most want physical controls. With this you can pull the weapons fader to 300% and turn up its coolant without looking away from the screen, and the LEDs above each fader light up as that system heats.

This is a rebuild of [ArtemisMidiKontrol](https://github.com/davr/ArtemisMidiKontrol) (2013) for Artemis Cosmos. The original moved the mouse and read the screen. This version talks to the game server directly through its built-in OSC listener. So it:

- works at any screen resolution and with any window layout, because it never touches the screen;
- doesn't need the engineering console on the same computer, or even open;
- reads the real heat values from the game instead of guessing from screenshots;
- works offline. The Windows download includes everything it needs.

## Download

| File | Use it for |
|---|---|
| **[CosmosMidiKontrol-Setup.exe](https://github.com/merlinlcb/CosmosMidiKontrol/releases/latest/download/CosmosMidiKontrol-Setup.exe)** | Windows installer: Start menu shortcuts, a settings file and an uninstaller. Doesn't need administrator rights. |
| **[CosmosMidiKontrol-Portable.zip](https://github.com/merlinlcb/CosmosMidiKontrol/releases/latest/download/CosmosMidiKontrol-Portable.zip)** | The same program without installing: unzip it and run `CosmosMidiKontrol.exe`. |
| [SHA256SUMS](https://github.com/merlinlcb/CosmosMidiKontrol/releases/latest/download/SHA256SUMS) | Checksums for both files. |

**Installing on an offline PC:** download either file on a computer with internet access, copy it over on a USB stick, and run it. Python and the MIDI library are bundled, and nothing is downloaded during install or use.

> [!NOTE]
> The program isn't code-signed. Windows SmartScreen may say *"Windows protected your PC"*. Click **More info → Run anyway**.

## Quick start

### 1. Prepare the controller (once)

1. Put the nanoKONTROL2 into **CC mode**: hold **SET** and **CYCLE** while plugging it in.
2. In Korg's **Kontrol Editor**, set **LED Mode** to **External** and write it to the controller. This lets the program control the LEDs.
3. **Close Kontrol Editor.** On Windows, only one program can use a MIDI device at a time.

### 2. Turn on OSC in the game (once)

Open the `settings.yaml` of the mission you play, for example `Artemis Cosmos\data\missions\legendarymissions\settings.yaml`, and add:

```yaml
OSC:
  enable: true
  port: 8000
  allow: ["127.0.0.1"]     # only this computer; add "192.168.1." to allow your network
```

OSC is part of the LegendaryMissions/sbs_utils library, **version 1.4.0 and later**. Missions built on an older library don't have it.

### 3. Play

Start Cosmos and a game, then run **Cosmos MIDI Kontrol** from the Start menu. You can also start it first; it keeps trying until the game answers.

```
Cosmos MIDI Kontrol 1.0.0
MIDI in:  nanoKONTROL2 1
MIDI out: nanoKONTROL2 1
Cosmos:   127.0.0.1:8000
Connected to Cosmos.
Faders:   1=beam  2=torp  3=impulse  4=warp  5=maneuver  6=sensors  7=front_shield  8=rear_shield
```

To stop it, close the window or press **Ctrl+C**. The LEDs switch off when it stops.

## The layout

<table>
<tr><th>Control</th><th>What it does</th></tr>
<tr><td><b>Faders 1–8</b></td><td>Power to the ship's engineering controls in order, <b>0–300%</b> (bottom to top).<br>A light cruiser has BEAM, TORP, IMPULSE, WARP, MANEUVER, SENSORS, FRONT SHIELD and REAR SHIELD. The order comes from the game, so other ships get their own controls.</td></tr>
<tr><td><b>Knobs 1–4</b></td><td>Coolant for the four systems: <b>Weapons</b>, <b>Engines</b>, <b>Sensors</b>, <b>Shields</b>.</td></tr>
<tr><td><b>S button</b></td><td>One <b>more</b> coolant for the system that column's fader powers.</td></tr>
<tr><td><b>R button</b></td><td>One <b>less</b> coolant for that system.</td></tr>
<tr><td><b>S / M / R LEDs</b></td><td>Heat of that column's system:<br>
  R lit = 20%+ &nbsp;·&nbsp; R + M = 40%+ &nbsp;·&nbsp; all three = 60%+ &nbsp;·&nbsp; <b>all three blinking = 80%+, overheating</b></td></tr>
</table>

Several controls can feed one system. BEAM and TORP both heat Weapons, so their two columns' LEDs always match. Coolant is shared across the ship (8 units on a light cruiser), and the game caps each system at what is left.

## Settings

The program reads **`cmk.ini`**, which sits next to `CosmosMidiKontrol.exe`. The installer adds a **Settings (cmk.ini)** shortcut to the Start menu that opens it in Notepad. Every setting is commented out until you need it:

```ini
[cmk]
host = 127.0.0.1        ; the computer running the Cosmos server
port = 8000             ; the game's OSC port
;slot = 2               ; drive the second player ship
device = nanoKONTROL2   ; part of the controller's MIDI port name
;controls = impulse,warp,front_shield,rear_shield   ; fixed fader order
;power_max = 3.0        ; power at the top of a fader (3.0 = 300%)
;coolant_max = 8        ; coolant at the top of a knob
```

Every setting also works as a command-line option (`--host`, `--port`, `--slot`, `--device`, `--midi-in`, `--midi-out`, `--channel`, `--controls`, `--power-max`, `--coolant-max`, `-v`), and a command-line value overrides the file. Run `CosmosMidiKontrol.exe --help` for the full list.

**Running the game on a different computer:** set `host` to the server's IP address, and add this computer's address to `allow` in the game's `settings.yaml`. The game server may also need UDP port 8000 open in Windows Firewall.

## Troubleshooting

<details>
<summary><b>"No MIDI input matching 'nanoKONTROL2'"</b></summary>

Run **List MIDI devices** from the Start menu (or `CosmosMidiKontrol.exe --list`) to see what Windows calls the controller. Then set `device` in `cmk.ini` to part of that name, or set `midi_in` and `midi_out` to the port numbers. If the controller isn't listed at all, close Korg Kontrol Editor and any DAW (music software) that might be holding the port, then replug the controller.
</details>

<details>
<summary><b>"No reply from Cosmos … yet"</b></summary>

- Is a game actually running? The listener starts when the game starts, not in the main menu.
- Is `OSC: enable: true` in the `settings.yaml` of **the mission you're playing**?
- Does `port` match on both sides?
- If the game is on another computer, is this computer's address in `allow`, and is the port open in its firewall?
</details>

<details>
<summary><b>The faders work but the LEDs stay dark</b></summary>

The LEDs are still in *Internal* mode. Set **LED Mode → External** in Korg Kontrol Editor and write it to the controller. If you have changed the controller's global MIDI channel, set `channel` in `cmk.ini` to match (0 = channel 1).
</details>

<details>
<summary><b>The faders do nothing</b></summary>

The controller isn't in CC mode. Unplug it, hold **SET + CYCLE**, and plug it back in. Turn on `verbose = true` to see every message the program sends.
</details>

<details>
<summary><b>My antivirus flagged the program</b></summary>

The program is built with PyInstaller, which some antivirus tools flag by mistake. The build runs in public on GitHub Actions from the source in this repository, and the release includes SHA256 checksums so you can check that your download matches it.
</details>

## Running from source

This works on Windows, Linux and macOS with Python 3.9 or newer:

```sh
pip install python-rtmidi
python cmk.py --list
python cmk.py
```

Tests:

```sh
python -m unittest -v test_cmk
```

One test runs the game's own OSC listener (from `sbs_utils`) on the mock engine from the game's dev tools, `cosmos_dev`, and checks the full round trip: faders change ship power, knobs change coolant, and game heat lights the LEDs. It runs only when it can find the game's library source and a Cosmos install. To point it at them, set `COSMOS_LIB` (a folder holding `sbs_utils/` and `cosmos_dev/`) and `COSMOS_DIR` (the Cosmos install).

To publish a release, push a version tag that matches `__version__` in `cmk.py`:

```sh
git tag v1.0.0 && git push origin v1.0.0
```

GitHub Actions then runs the tests, builds the installer and portable zip on Windows, and publishes them with checksums.

## How it works

```mermaid
flowchart LR
    K["nanoKONTROL2"] -- "MIDI CC" --> B["Cosmos MIDI Kontrol"]
    B -- "LED on/off" --> K
    B -- "OSC over UDP: /eng/power/beam 2.5, /eng/coolant/0 3" --> G["Cosmos server<br/>(sbs_utils OSC listener)"]
    G -- "/state/heat/0 0.62, /eng/power/…" --> B
```

When it starts, the program sends `/feedback 0`. That tells the game to send the ship's state back to the same UDP port, including the full list of engineering controls, which sets the fader order. After that, the game sends only values that changed, a few times a second. The program repeats the request every 30 seconds, so it reconnects on its own when you start a new game.

The program never changes what the game accepts. It only sends messages the game's OSC listener is built to handle, and the listener checks every message against its own address table.

## Credits

- **[davr/ArtemisMidiKontrol](https://github.com/davr/ArtemisMidiKontrol)**: the original idea and the controller layout, for Artemis Spaceship Bridge (2013).
- **[sbs_utils](https://github.com/artemis-sbs/sbs_utils)**: the Artemis Cosmos scripting library whose OSC listener this connects to.

This is a fan-made tool. It isn't affiliated with or endorsed by the makers of Artemis Cosmos.

## License

[MIT](LICENSE)
