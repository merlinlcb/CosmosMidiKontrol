#!/usr/bin/env python3
"""Cosmos MIDI Kontrol: a Korg nanoKONTROL2 as an engineering console for Artemis Cosmos.

A rebuild of davr's ArtemisMidiKontrol (2013, for Artemis 2.x). That one clicked the mouse
at fixed screen coordinates and screen-scraped heat bars. Cosmos has its own OSC listener
inside the game server (sbs_utils `procedural/osc.py`, switched on by the "OSC" setting),
so this talks to the ship directly: no mouse, no screen, any resolution, any OS, and it
can run on a different machine from the game.

    MIDI controller  --(CC)-->  cmk.py  --(OSC/UDP :8000)-->  Cosmos server
                     <--(LED)--         <--(state feedback)--

Layout (nanoKONTROL2 in CC mode, factory CC numbers):

    Fader 1-8        power to engineering control 1-8, 0..300% (BEAM, TORP, IMPULSE, ...)
    Knob 1-4         coolant on system 0-3 (Weapons, Engines, Sensors, Shields)
    S button 1-8     +1 coolant to the system fader N feeds
    R button 1-8     -1 coolant to the system fader N feeds
    S/M/R LEDs 1-8   heat of the system fader N feeds: R, R+M, R+M+S, blinking = 80%+

Only the standard library is needed for the protocol; the MIDI side needs python-rtmidi.
"""
import argparse
import configparser
import os
import select
import signal
import socket
import struct
import sys
import time

__version__ = "1.0.0"

# --- nanoKONTROL2 (CC mode) --------------------------------------------------------------

FADER = 0x00        # 0x00-0x07
KNOB = 0x10         # 0x10-0x17
SOLO = 0x20         # 0x20-0x27  "S" buttons / LEDs
MUTE = 0x30         # 0x30-0x37  "M"
REC = 0x40          # 0x40-0x47  "R"
COLUMNS = 8

# --- the ship -------------------------------------------------------------------------

# The engine's own table for a TSN light cruiser (captured from a live 1.3.7 engine by
# cosmos_dev's mock): eight controls feeding four heat/coolant systems. Used until the
# game tells us the real list, and to work out which system a control heats.
DEFAULT_CONTROLS = ["beam", "torp", "impulse", "warp", "maneuver", "sensors",
                    "front_shield", "rear_shield"]
SYSTEMS = 4
SYSTEM_NAMES = ["Weapons", "Engines", "Sensors", "Shields"]
_SYSTEM_HINTS = [
    (0, ("beam", "torp", "weapon", "missile", "turret")),
    (1, ("impulse", "warp", "maneuver", "jump", "drive", "engine")),
    (2, ("sensor", "scan")),
    (3, ("shield",)),
]

KEEPALIVE = 30.0    # the game forgets a sender after 600 s of silence; stay well inside
BLINK = 0.2         # seconds per blink half-cycle when overheating


def norm(name):
    """The game's own name normalisation for /eng/power/<name>."""
    return str(name).strip().lower().replace(" ", "_").replace("-", "_")


def system_of(control):
    """Which heat/coolant system (0-3) a control feeds, or None if unknown."""
    c = norm(control)
    for sysi, hints in _SYSTEM_HINTS:
        if any(h in c for h in hints):
            return sysi
    return None


# --- OSC 1.0 codec -------------------------------------------------------------------

def _pad(n):
    return (4 - n % 4) % 4


def _osc_str(s):
    b = str(s).encode("utf-8") + b"\0"
    return b + b"\0" * _pad(len(b))


def _read_str(data, i):
    end = data.index(b"\0", i)
    n = end - i + 1
    return data[i:end].decode("utf-8"), i + n + _pad(n)


def osc_encode(address, *args):
    tags, payload = ",", b""
    for a in args:
        if a is True:
            tags += "T"
        elif a is False:
            tags += "F"
        elif a is None:
            tags += "N"
        elif isinstance(a, int):
            tags += "i"
            payload += struct.pack(">i", a)
        elif isinstance(a, float):
            tags += "f"
            payload += struct.pack(">f", a)
        else:
            tags += "s"
            payload += _osc_str(a)
    return _osc_str(address) + _osc_str(tags) + payload


def osc_decode(data):
    """Every message in a packet as [(address, [args])], bundles flattened."""
    if data[:8] == b"#bundle\0":
        out, i = [], 16
        while i < len(data):
            size = struct.unpack(">i", data[i:i + 4])[0]
            i += 4
            if size <= 0 or i + size > len(data):
                raise ValueError("bad bundle element size")
            out.extend(osc_decode(data[i:i + size]))
            i += size
        return out
    address, i = _read_str(data, 0)
    if not address.startswith("/"):
        raise ValueError("not an OSC address")
    if i >= len(data):
        return [(address, [])]
    tags, i = _read_str(data, i)
    args = []
    for t in tags[1:]:
        if t in "if":
            args.append(struct.unpack(">i" if t == "i" else ">f", data[i:i + 4])[0])
            i += 4
        elif t in "hd":
            args.append(struct.unpack(">q" if t == "h" else ">d", data[i:i + 8])[0])
            i += 8
        elif t == "s":
            s, i = _read_str(data, i)
            args.append(s)
        elif t in "TFN":
            args.append({"T": True, "F": False, "N": None}[t])
        else:
            raise ValueError(f"unsupported OSC type {t!r}")
    return [(address, args)]


# --- the bridge: pure logic, no I/O ----------------------------------------------------

class Bridge:
    """Turns MIDI CCs into OSC messages and game state into LED states.

    No sockets or MIDI ports here, so it can be tested on its own.
    """

    def __init__(self, controls=None, power_max=3.0, coolant_max=8):
        self.pinned = controls is not None          # --controls given: never relearn
        self.controls = [norm(c) for c in (controls or DEFAULT_CONTROLS)][:COLUMNS]
        self.power_max = float(power_max)
        self.coolant_max = int(coolant_max)
        self.heat = [0.0] * SYSTEMS
        self.coolant = [0] * SYSTEMS
        self.power = {}
        self.connected = False      # heard anything from the game yet
        self._learning = False
        self._pending = []

    # -- MIDI in -> OSC out

    def midi(self, cc, value):
        """One control change from the controller. Returns OSC messages to send."""
        if FADER <= cc < FADER + COLUMNS:
            col = cc - FADER
            if col < len(self.controls):
                level = round(value / 127.0 * self.power_max, 3)
                return [(f"/eng/power/{self.controls[col]}", [level])]
        elif KNOB <= cc < KNOB + SYSTEMS:
            sysi = cc - KNOB
            amount = int(round(value / 127.0 * self.coolant_max))
            self.coolant[sysi] = amount
            return [(f"/eng/coolant/{sysi}", [amount])]
        elif value >= 64 and (SOLO <= cc < SOLO + COLUMNS or REC <= cc < REC + COLUMNS):
            col = cc & 0x0F
            sysi = system_of(self.controls[col]) if col < len(self.controls) else None
            if sysi is not None:
                step = 1 if cc < MUTE else -1
                amount = max(0, min(self.coolant_max, self.coolant[sysi] + step))
                self.coolant[sysi] = amount
                return [(f"/eng/coolant/{sysi}", [amount])]
        return []

    # -- OSC in (game state)

    def start_learning(self):
        """Call when asking the game for a full resend: rebuild the control list from it."""
        self._learning = not self.pinned
        self._pending = []

    def osc(self, address, args):
        self.connected = True
        value = args[0] if args else 0
        parts = address.split("/")
        if address.startswith("/eng/power/"):
            name = parts[3]
            self.power[name] = float(value)
            if self._learning and name not in self._pending:
                self._pending.append(name)
        elif address.startswith("/state/heat/"):
            i = int(parts[3])
            if 0 <= i < SYSTEMS:
                self.heat[i] = float(value)
            # The game sends the power block then /state/heat/0 in one full resend.
            if self._learning and self._pending and i == 0:
                self.controls = self._pending[:COLUMNS]
                self._learning = False
        elif address.startswith("/eng/coolant/"):
            i = int(parts[3])
            if 0 <= i < SYSTEMS:
                self.coolant[i] = int(value)

    # -- LEDs

    def leds(self, now):
        """{cc: on} for every S/M/R LED, from each column's system heat."""
        out = {}
        blink_on = int(now / BLINK) % 2 == 0
        for col in range(COLUMNS):
            sysi = system_of(self.controls[col]) if col < len(self.controls) else None
            heat = self.heat[sysi] if sysi is not None else 0.0
            if heat >= 0.8:
                bar = 3 if blink_on else 0
            else:
                bar = 3 if heat >= 0.6 else 2 if heat >= 0.4 else 1 if heat >= 0.2 else 0
            out[REC + col] = bar >= 1
            out[MUTE + col] = bar >= 2
            out[SOLO + col] = bar >= 3
        return out


# --- the network side -----------------------------------------------------------------

class Link:
    """One UDP socket to the game: sends commands, receives state on the same port."""

    def __init__(self, bridge, host="127.0.0.1", port=8000, slot=None):
        self.bridge = bridge
        self.dest = (socket.gethostbyname(host), int(port))
        self.slot = slot
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("0.0.0.0", 0))
        self.sock.setblocking(False)
        self.next_keepalive = 0.0

    def send(self, address, *args):
        try:
            self.sock.sendto(osc_encode(address, *args), self.dest)
        except OSError as e:
            print(f"send to {self.dest[0]}:{self.dest[1]} failed: {e}", file=sys.stderr)

    def hello(self):
        """Register with the game: which ship, and send state back to THIS socket."""
        if self.slot:
            self.send("/bind", int(self.slot))
        self.bridge.start_learning()
        self.send("/feedback", 0)    # also makes the game resend every value

    def poll(self, now, timeout=0.0):
        if now >= self.next_keepalive:
            self.next_keepalive = now + KEEPALIVE
            self.hello()
        try:
            ready, _, _ = select.select([self.sock], [], [], timeout)
        except (OSError, ValueError):
            return
        if not ready:
            return
        while True:
            try:
                data, _addr = self.sock.recvfrom(4096)
            except (BlockingIOError, InterruptedError):
                return
            except OSError:
                # Windows: ICMP "port unreachable" from an earlier send (game not up yet).
                return
            try:
                for address, args in osc_decode(data):
                    self.bridge.osc(address, args)
            except Exception:
                pass    # one bad packet is not worth stopping for

    def close(self):
        self.sock.close()


# --- the MIDI side -------------------------------------------------------------------

def _rtmidi():
    try:
        import rtmidi
    except ImportError:
        sys.exit("python-rtmidi is not installed: pip install python-rtmidi")
    return rtmidi


def _find_port(midi, want):
    ports = midi.get_ports()
    if isinstance(want, int) or (isinstance(want, str) and want.isdigit()):
        i = int(want)
        return i if 0 <= i < len(ports) else None
    for i, name in enumerate(ports):
        if want.lower() in name.lower():
            return i
    return None


def list_ports():
    rtmidi = _rtmidi()
    for label, cls in (("Inputs", rtmidi.MidiIn), ("Outputs", rtmidi.MidiOut)):
        print(f"{label}:")
        for i, name in enumerate(cls().get_ports()):
            print(f"  {i}: {name}")


def run(args):
    rtmidi = _rtmidi()
    midi_in, midi_out = rtmidi.MidiIn(), rtmidi.MidiOut()
    pin = _find_port(midi_in, args.midi_in or args.device)
    if pin is None:
        list_ports()
        sys.exit(f"No MIDI input matching {args.midi_in or args.device!r}. "
                 "Use --device or --midi-in (see the list above).")
    midi_in.open_port(pin)
    print(f"MIDI in:  {midi_in.get_ports()[pin]}")
    pout = _find_port(midi_out, args.midi_out or args.device)
    if pout is not None:
        midi_out.open_port(pout)
        print(f"MIDI out: {midi_out.get_ports()[pout]}")
    else:
        print("MIDI out: none found - LEDs off")
        midi_out = None

    bridge = Bridge(controls=args.controls.split(",") if args.controls else None,
                    power_max=args.power_max, coolant_max=args.coolant_max)
    link = Link(bridge, args.host, args.port, args.slot)
    print(f"Cosmos:   {args.host}:{args.port}" + (f" (ship slot {args.slot})" if args.slot else ""))

    lit = {}
    started = time.monotonic()
    warned = said_hello = False
    shown_controls = None

    def set_led(cc, on):
        if midi_out is not None and lit.get(cc) != on:
            lit[cc] = on
            midi_out.send_message([0xB0 | args.channel, cc, 127 if on else 0])

    def all_off():
        for cc in list(lit):
            set_led(cc, False)
    _on_close.append(all_off)

    try:
        while True:
            now = time.monotonic()
            link.poll(now, timeout=0.005)

            # Drain the MIDI queue, keeping only the newest value per CC: a fader
            # swept end to end sends ~100 messages and only the last one matters.
            latest = {}
            while True:
                msg = midi_in.get_message()
                if msg is None:
                    break
                data = msg[0]
                if len(data) == 3 and data[0] & 0xF0 == 0xB0:
                    cc, value = data[1], data[2]
                    if value >= 64 and (SOLO <= cc < SOLO + COLUMNS or REC <= cc < REC + COLUMNS):
                        for address, a in bridge.midi(cc, value):   # every press counts
                            link.send(address, *a)
                    else:
                        latest[cc] = value
            for cc, value in latest.items():
                for address, a in bridge.midi(cc, value):
                    link.send(address, *a)
                    if args.verbose:
                        print(f"  {address} {a[0]}")

            for cc, on in bridge.leds(now).items():
                set_led(cc, on)

            if bridge.connected and not said_hello:
                said_hello = True
                print("Connected to Cosmos.")
            if not bridge.connected and not warned and now - started > 5:
                warned = True
                print(f"No reply from Cosmos at {args.host}:{args.port} yet. Is a game "
                      "running, and OSC enabled in the game's settings? (still trying)")
            if bridge.controls != shown_controls:
                shown_controls = list(bridge.controls)
                print("Faders:   " + "  ".join(f"{i + 1}={c}" for i, c in enumerate(shown_controls)))
    except KeyboardInterrupt:
        pass
    finally:
        all_off()
        link.close()


def _stop(_signum, _frame):
    raise KeyboardInterrupt


# --- settings file, and behaving well when double-clicked on Windows -----------------

CONFIG_NAME = "cmk.ini"


def app_dir():
    """The folder holding the program: the .exe when built, else this script."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def load_config(path):
    """The [cmk] section of an ini file as {option: text}. No file -> {}."""
    cp = configparser.ConfigParser()
    try:
        with open(path, encoding="utf-8") as f:
            cp.read_file(f)
    except FileNotFoundError:
        return {}
    if not cp.has_section("cmk"):
        return {}
    return {k.replace("-", "_"): v.strip() for k, v in cp.items("cmk") if v.strip()}


def _owns_console():
    """True when Windows opened a console just for us (double-clicked, not run from a
    prompt), so the window would vanish on exit before anyone could read it."""
    if os.name != "nt":
        return False
    try:
        import ctypes
        return ctypes.windll.kernel32.GetConsoleProcessList((ctypes.c_uint * 2)(), 2) == 1
    except Exception:
        return False


_on_close = []      # run when the console window is closed (Windows), e.g. LEDs off


def _watch_console_close():
    """Closing the console window kills the process without a KeyboardInterrupt, so
    the LEDs would stay lit. Windows gives a close handler a few seconds to tidy up."""
    if os.name != "nt":
        return
    try:
        import ctypes
        from ctypes import wintypes
        HANDLER = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.DWORD)

        def handler(event):
            if event in (2, 5, 6):      # close, logoff, shutdown
                for fn in _on_close:
                    try:
                        fn()
                    except Exception:
                        pass
            return False                # let Windows carry on closing
        _watch_console_close.handler = HANDLER(handler)     # keep it alive
        ctypes.windll.kernel32.SetConsoleCtrlHandler(_watch_console_close.handler, True)
    except Exception:
        pass


def main(argv=None):
    """Entry point. When double-clicked on Windows, waits for Enter before closing."""
    pause = _owns_console()
    code = 0
    try:
        _main(argv)
    except SystemExit as e:
        if isinstance(e.code, str):
            print(e.code, file=sys.stderr)
            code = 1
        else:
            code = e.code or 0
    except KeyboardInterrupt:
        pass
    if pause:
        try:
            input("\nPress Enter to close...")
        except (EOFError, KeyboardInterrupt):
            pass
    sys.exit(code)


def _main(argv=None):
    pre = argparse.ArgumentParser(add_help=False)
    pre.add_argument("--config", default=os.path.join(app_dir(), CONFIG_NAME))
    known, _ = pre.parse_known_args(argv)

    p = argparse.ArgumentParser(
        description="Korg nanoKONTROL2 -> Artemis Cosmos engineering, over OSC.",
        epilog=f"Every option can also be set in {CONFIG_NAME} next to the program, "
               "under a [cmk] section (for example: host = 192.168.1.20).")
    p.add_argument("--config", default=known.config, help=f"settings file (default: {CONFIG_NAME} next to the program)")
    p.add_argument("--host", default="127.0.0.1", help="the Cosmos server (default 127.0.0.1)")
    p.add_argument("--port", type=int, default=8000, help="the game's OSC port (default 8000)")
    p.add_argument("--slot", type=int, help="drive player ship slot N (default: the first ship)")
    p.add_argument("--device", default="nanoKONTROL2", help="MIDI port name to look for (default nanoKONTROL2)")
    p.add_argument("--midi-in", help="MIDI input port: number or name (overrides --device)")
    p.add_argument("--midi-out", help="MIDI output port for LEDs: number or name (overrides --device)")
    p.add_argument("--channel", type=int, default=0, help="MIDI channel for LEDs, 0-15 (default 0)")
    p.add_argument("--controls", help="pin fader order, e.g. beam,torp,impulse (default: ask the game)")
    p.add_argument("--power-max", type=float, default=3.0, help="fader top = this power (default 3.0 = 300%%)")
    p.add_argument("--coolant-max", type=int, default=8, help="knob top = this much coolant (default 8)")
    p.add_argument("--list", action="store_true", help="list MIDI ports and exit")
    p.add_argument("-v", "--verbose", action="store_true", help="print every message sent")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    # The settings file supplies defaults; anything on the command line still wins.
    # argparse runs string defaults through each option's type, so bad values are
    # reported the same way as on the command line.
    config = load_config(known.config)
    dests = {a.dest for a in p._actions}
    for key in [k for k in config if k not in dests or k in ("help", "version", "config")]:
        print(f"{known.config}: ignoring unknown setting {key!r}", file=sys.stderr)
        del config[key]
    for flag in ("list", "verbose"):
        if flag in config:
            config[flag] = config[flag].lower() in ("1", "true", "yes", "on")
    p.set_defaults(**config)

    args = p.parse_args(argv)
    sys.stdout.reconfigure(line_buffering=True)     # status lines show up even when piped
    signal.signal(signal.SIGTERM, _stop)            # a kill turns the LEDs off on the way out
    _watch_console_close()
    print(f"Cosmos MIDI Kontrol {__version__}" + (f"  (settings: {known.config})" if config else ""))
    if args.list:
        list_ports()
        return
    run(args)


if __name__ == "__main__":
    main()
