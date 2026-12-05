<p align="center">
  <img src="docs/banner.svg" alt="Cosmos MIDI Kontrol: eight faders for power, knobs for coolant, LEDs for heat" width="100%">
</p>

<p align="center">
  <a href="https://github.com/merlinlcb/CosmosMidiKontrol/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/merlinlcb/CosmosMidiKontrol?style=flat-square&color=38bdf8"></a>
  <a href="https://github.com/merlinlcb/CosmosMidiKontrol/actions/workflows/release.yml"><img alt="Build" src="https://img.shields.io/github/actions/workflow/status/merlinlcb/CosmosMidiKontrol/release.yml?style=flat-square"></a>
  <img alt="Windows, Linux, macOS" src="https://img.shields.io/badge/platform-Windows%20%7C%20Linux%20%7C%20macOS-475569?style=flat-square">
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-22c55e?style=flat-square"></a>
</p>

<p align="center">
  <b>Turn a MIDI control surface into a hands-on engineering console for <a href="https://artemisspaceshipbridge.com/">Artemis Cosmos</a>.</b><br>
  Faders set power and knobs or buttons set coolant. On a <b>Peavey StudioMix</b>, the motorized faders follow the game. On a <b>Korg nanoKONTROL2</b>, LEDs warn you when a system is overheating.
</p>

---

## Contents

- [Why](#why)
- [Supported controllers](#supported-controllers)
- [Download](#download)
- [Setup](#setup)
  - [1. Turn on OSC in the game](#1-turn-on-osc-in-the-game)
  - [2a. Korg nanoKONTROL2](#2a-korg-nanokontrol2)
  - [2b. Peavey StudioMix](#2b-peavey-studiomix)
  - [3. Run it](#3-run-it)
- [Settings](#settings)
- [Troubleshooting](#troubleshooting)
- [Running from source](#running-from-source)
- [How it works](#how-it-works)
- [Credits](#credits)

## Why

Engineering is the station where you most want physical controls. With this you can pull the weapons fader to 300% and add coolant without looking away from the screen. On a motorized controller, if someone drags a slider on the engineering screen, the matching fader moves with it.

This is a rebuild of [ArtemisMidiKontrol](https://github.com/davr/ArtemisMidiKontrol) (2013) for Artemis Cosmos. The original moved the mouse and read the screen. This version talks to the game server directly through its built-in OSC listener. So it:

- works at any screen resolution and with any window layout, because it never touches the screen;
- doesn't need the engineering console on the same computer, or even open;
- reads the real power, coolant and heat values from the game;
- works offline. The Windows download includes everything it needs.

## Supported controllers

<table>
<tr><th></th><th>Korg nanoKONTROL2</th><th>Peavey StudioMix</th></tr>
<tr><td><b>Faders 1–8</b></td><td colspan="2" align="center">Power to the ship's 8 engineering controls in order, 0–300%<br><sub>light cruiser: BEAM · TORP · IMPULSE · WARP · MANEUVER · SENSORS · FRONT SHIELD · REAR SHIELD</sub></td></tr>
<tr><td><b>Faders follow the game</b></td><td>No (not motorized)</td><td><b>Yes</b>. Drag a slider in the game and the fader moves.</td></tr>
<tr><td><b>Coolant</b></td><td>Knobs 1–4 set coolant on Weapons, Engines, Sensors, Shields.<br>S = +1, R = −1 for that column's system.</td><td>Channel button = +1 for that fader's system.<br>Hold <b>master button</b> + channel button = −1.<br>Optionally, 4 encoders (<a href="#find-the-encoder-numbers-optional">set up once</a>).</td></tr>
<tr><td><b>Heat display</b></td><td>S/M/R LEDs: R at 20%, R+M at 40%, all three at 60%, <b>blinking at 80%+</b></td><td>—</td></tr>
<tr><td><b>Connects by</b></td><td>USB</td><td>MIDI cables through a USB MIDI interface</td></tr>
</table>

The program asks the game for the ship's control list when it starts, so the faders always match the ship you're flying. Several controls can feed one system: BEAM and TORP both heat Weapons. Coolant is shared across the ship (8 units on a light cruiser), and the game caps each system at what is left.

## Download

| File | Use it for |
|---|---|
| **[CosmosMidiKontrol-Setup.exe](https://github.com/merlinlcb/CosmosMidiKontrol/releases/latest/download/CosmosMidiKontrol-Setup.exe)** | Windows installer: Start menu shortcuts, a settings file and an uninstaller. Doesn't need administrator rights. |
| **[CosmosMidiKontrol-Portable.zip](https://github.com/merlinlcb/CosmosMidiKontrol/releases/latest/download/CosmosMidiKontrol-Portable.zip)** | The same program without installing: unzip it and run `CosmosMidiKontrol.exe`. |
| [SHA256SUMS](https://github.com/merlinlcb/CosmosMidiKontrol/releases/latest/download/SHA256SUMS) | Checksums for both files. |

**Installing on an offline PC:** download the installer on a computer with internet access, copy it over on a USB stick, and run it. Python and the MIDI library are bundled, and nothing is downloaded during install or use.

> [!NOTE]
> The program isn't code-signed. Windows SmartScreen may say *"Windows protected your PC"*. Click **More info → Run anyway**.

## Setup

### 1. Turn on OSC in the game

This is needed for every controller and only has to be done once.

1. Find the mission folder you play, for example
   `Artemis Cosmos\data\missions\legendarymissions\`
2. Open its **`settings.yaml`** in Notepad and add these lines at the end:

   ```yaml
   OSC:
     enable: true
     port: 8000
     allow: ["127.0.0.1"]
   ```

   `allow` lists who may send commands. `127.0.0.1` means *this computer only*. If the program runs on a different PC from the game server, add the start of your network's addresses, for example `["127.0.0.1", "192.168.1."]`.
3. Save the file. The listener starts when a game starts, not in the main menu.

> [!IMPORTANT]
> OSC is part of the LegendaryMissions/sbs_utils library, **version 1.4.0 and later**. Missions built on an older library don't have it.

### 2a. Korg nanoKONTROL2

Do this once:

1. **CC mode:** unplug it, hold **SET** and **CYCLE**, and plug it back in.
2. **LED mode:** in Korg's **Kontrol Editor**, set *LED Mode* to **External** and write it to the controller. This lets the program control the LEDs.
3. **Close Kontrol Editor.** On Windows, only one program can use a MIDI device at a time.

That's it. The default settings are for the nanoKONTROL2.

### 2b. Peavey StudioMix

**Connect it:**

1. Plug the StudioMix into the wall with a standard mains (IEC) cable. Its power supply is built in and takes 100–240 V.
2. You need a **USB MIDI interface with one input and one output**. Any class-compliant one works without installing a driver, which suits an offline PC. Connect two cables:
   - StudioMix **MIDI OUT** → interface **MIDI IN** (so the faders and buttons reach the PC)
   - Interface **MIDI OUT** → StudioMix **MIDI IN** (so the motors can move). Without this cable the controls still work, but the faders won't follow the game.
3. Plug the interface into the PC. Leave the StudioMix on its factory settings: it sends on **MIDI channel 16**, which is what the program expects.

**Tell the program it's a StudioMix:** open **Settings (cmk.ini)** from the Start menu and change the first setting to

```ini
controller = studiomix
```

The program then uses the first MIDI interface it finds. If the PC has more than one, run **List MIDI devices** from the Start menu and set `device` to part of the interface's name:

```ini
device = UM-ONE
```

When it starts, every motorized fader moves to the game's current power level. After that:

| Do this | And this happens |
|---|---|
| Move fader 1–8 | Sets power for that control. The program leaves that fader's motor alone while you move it. |
| Drag a slider in the game with the mouse | The matching fader moves to the same place. |
| Press a channel button (under a fader) | +1 coolant for the system that fader powers. |
| Hold the **master** button and press a channel button | −1 coolant for that system. |

#### Find the encoder numbers (optional)

The StudioMix's encoder numbers have never been published, so you need to look them up once if you want to use four of its encoders for coolant:

1. In `cmk.ini`, set `monitor = true`.
2. Start the program and turn **one encoder at a time**. Each click prints a line like

   ```
   NRPN 3015 = 1  (channel 16)
   ```

   The first number is that encoder's NRPN number (its ID). `1` means one step clockwise, and `16383` means one step anticlockwise.
3. Choose four encoders for **Weapons, Engines, Sensors and Shields**, and list their numbers in that order:

   ```ini
   coolant_encoders = 3015,3016,3017,3018
   monitor = false
   ```

Each click then adds or removes one unit of coolant. The same monitor shows the numbers of every other control too, which is useful if your unit has the third-party *fadeOS* firmware, which can change them.

#### Fader range

Out of the box, the top of a StudioMix fader counts as `16000`. If full power is never quite reached, raise `fader_max` toward `16383`. If the last bit of travel does nothing, lower it. Check what your faders send at the top with `monitor = true`.

### 3. Run it

Start Cosmos and a game, then run **Cosmos MIDI Kontrol** from the Start menu or desktop. You can also start it first; it keeps trying until the game answers.

```
Cosmos MIDI Kontrol 1.1.0  (settings: C:\Users\you\AppData\Local\Programs\CosmosMidiKontrol\cmk.ini)
Controller: StudioMix
MIDI in:  UM-ONE
MIDI out: UM-ONE
Cosmos:   127.0.0.1:8000
Connected to Cosmos.
Faders:   1=beam  2=torp  3=impulse  4=warp  5=maneuver  6=sensors  7=front_shield  8=rear_shield
```

To stop it, close the window or press **Ctrl+C**.

## Settings

Settings live in **`cmk.ini`** next to `CosmosMidiKontrol.exe`. The Start menu's **Settings (cmk.ini)** shortcut opens it in Notepad. A setting with `;` in front is switched off; remove the `;` to use it.

| Setting | Default | |
|---|---|---|
| `controller` | `nanokontrol2` | `nanokontrol2` or `studiomix` |
| `host` | `127.0.0.1` | The computer running the Cosmos server |
| `port` | `8000` | The game's OSC port (the same as in `settings.yaml`) |
| `slot` | first ship | Which player ship to drive: `1`, `2`, … |
| `device` | see above | Part of the MIDI port's name |
| `midi_in`, `midi_out` | | MIDI ports by number (from *List MIDI devices*), if `device` isn't enough |
| `channel` | 0 / 15 | MIDI channel, counting from 0 (15 = channel 16, the StudioMix's) |
| `controls` | from the game | Fixed fader order, e.g. `impulse,warp,front_shield,rear_shield` |
| `power_max` | `3.0` | Power at the top of a fader (3.0 = 300%) |
| `coolant_max` | `8` | The most coolant one system can get |
| `fader_max` | `16000` | StudioMix: raw value at the top of a fader |
| `coolant_encoders` | | StudioMix: four encoder numbers for coolant |
| `monitor` | `false` | Print every message from the controller |
| `verbose` | `false` | Print every message sent to the game |

Every setting also works as a command-line option, for example `--controller studiomix` or `--coolant-encoders 1,2,3,4`. A command-line value overrides the file. Run `CosmosMidiKontrol.exe --help` for the list.

**Running the game on a different computer:** set `host` to the server's IP address, and add this computer's address to `allow` in the game's `settings.yaml`. The game server may also need UDP port 8000 open in Windows Firewall.

## Troubleshooting

<details>
<summary><b>"No MIDI input matching …"</b></summary>

Run **List MIDI devices** from the Start menu (or `CosmosMidiKontrol.exe --list`) to see what Windows calls your controller or interface. Then set `device` in `cmk.ini` to part of that name, or set `midi_in` and `midi_out` to the port numbers. If it isn't listed at all, close any other music software (Kontrol Editor, a DAW, MIDI-OX) that might be holding the port, then replug it.
</details>

<details>
<summary><b>"No reply from Cosmos … yet"</b></summary>

- Is a game actually running? The listener starts when the game starts, not in the main menu.
- Is `OSC: enable: true` in the `settings.yaml` of **the mission you're playing**?
- Does `port` match on both sides?
- If the game is on another computer, is this computer's address in `allow`, and is the port open in its firewall?
</details>

<details>
<summary><b>StudioMix: the controls work but the faders don't follow the game</b></summary>

- Check the second cable: interface **MIDI OUT → StudioMix MIDI IN**.
- The program prints `MIDI out: none found` when it couldn't open an output port. Set `midi_out` in `cmk.ini`.
- Turn on `monitor = true` and move a fader. If the lines say a channel other than 16, set `channel` to that number minus 1.
</details>

<details>
<summary><b>StudioMix: nothing happens when I move a fader</b></summary>

Turn on `monitor = true`. If moving a fader prints nothing, the StudioMix isn't reaching the PC: check the **StudioMix MIDI OUT → interface MIDI IN** cable and the `device` setting. If it prints NRPN numbers other than 3500–3507, the unit may have custom firmware. Open an issue with what it printed and I'll add support.
</details>

<details>
<summary><b>nanoKONTROL2: the faders work but the LEDs stay dark</b></summary>

The LEDs are still in *Internal* mode. Set **LED Mode → External** in Korg Kontrol Editor and write it to the controller.
</details>

<details>
<summary><b>nanoKONTROL2: the faders do nothing</b></summary>

The controller isn't in CC mode. Unplug it, hold **SET + CYCLE**, and plug it back in. Turn on `monitor = true` to see what it sends.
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
python cmk.py --controller studiomix
```

Tests:

```sh
python -m unittest -v test_cmk
```

One group of tests runs the game's own OSC listener (from `sbs_utils`) on the mock engine from the game's dev tools, `cosmos_dev`, and checks the full round trip: faders change ship power, knobs change coolant, game heat lights the LEDs, and a slider dragged in the game moves a StudioMix motor. These tests run only when they can find the game's library source and a Cosmos install. To point them at both, set `COSMOS_LIB` (a folder holding `sbs_utils/` and `cosmos_dev/`) and `COSMOS_DIR` (the Cosmos install).

To publish a release, push a version tag that matches `__version__` in `cmk.py`:

```sh
git tag v1.1.0 && git push origin v1.1.0
```

GitHub Actions then runs the tests, builds the installer and portable zip on Windows, and publishes them with checksums.

## How it works

```mermaid
flowchart LR
    K["MIDI controller"] -- "faders, knobs, buttons" --> B["Cosmos MIDI Kontrol"]
    B -- "LEDs / fader motors" --> K
    B -- "OSC over UDP: /eng/power/beam 2.5, /eng/coolant/0 3" --> G["Cosmos server<br/>(sbs_utils OSC listener)"]
    G -- "/eng/power/…, /state/heat/0 0.62" --> B
```

When it starts, the program sends `/feedback 0`. That tells the game to send the ship's state back to the same UDP port, including the full list of engineering controls, which sets the fader order. After that, the game sends only values that changed, a few times a second. The program repeats the request every 30 seconds, so it reconnects on its own when you start a new game.

The StudioMix sends each control as an NRPN (a MIDI message type that gives every control its own number) on channel 16. To move a motor, the program sends the fader its own NRPN back with the game's value. It holds off moving a fader for a second after you've touched it, and ignores the fader reporting its own motor moves, so the motor never fights your hand.

The program never changes what the game accepts. It only sends messages the game's OSC listener is built to handle, and the listener checks every message against its own address table.

## Credits

- **[davr/ArtemisMidiKontrol](https://github.com/davr/ArtemisMidiKontrol)**: the original idea and the nanoKONTROL2 layout, for Artemis Spaceship Bridge (2013).
- **[sbs_utils](https://github.com/artemis-sbs/sbs_utils)**: the Artemis Cosmos scripting library whose OSC listener this connects to.
- **Arthur B. Hunkins**, whose [StudioMix notes](http://www.arthunkins.com/StudioMix.txt) list its fader and button NRPNs, and the [Bome forum thread](https://forum.bome.com/t/midi-translator/1001) that confirmed sending a fader's NRPN back moves its motor.

This is a fan-made tool. It isn't affiliated with or endorsed by the makers of Artemis Cosmos, Korg or Peavey.

## License

[MIT](LICENSE)
