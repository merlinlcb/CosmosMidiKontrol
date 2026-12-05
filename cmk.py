#!/usr/bin/env python3
"""Cosmos MIDI Kontrol: a MIDI controller as an engineering console for Artemis Cosmos.

Supports the Korg nanoKONTROL2 (below) and the Peavey StudioMix, whose motorised faders
follow the game (see the StudioMix class).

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

__version__ = "1.1.0"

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

    # -- controller actions -> OSC out. Each returns the OSC messages to send.

    def set_power(self, col, fraction):
        """Fader `col` (0-based) at `fraction` (0..1) of its travel."""
        if not 0 <= col < len(self.controls):
            return []
        name = self.controls[col]
        level = round(max(0.0, min(1.0, fraction)) * self.power_max, 3)
        self.power[name] = level        # what the game will echo back; motors compare to it
        return [(f"/eng/power/{name}", [level])]

    def set_coolant(self, sysi, amount):
        if not 0 <= sysi < SYSTEMS:
            return []
        amount = max(0, min(self.coolant_max, int(amount)))
        self.coolant[sysi] = amount
        return [(f"/eng/coolant/{sysi}", [amount])]

    def step_coolant(self, col, step):
        """One more (+1) or less (-1) coolant for the system fader `col` powers."""
        sysi = system_of(self.controls[col]) if 0 <= col < len(self.controls) else None
        if sysi is None:
            return []
        return self.set_coolant(sysi, self.coolant[sysi] + step)

    def midi(self, cc, value):
        """One nanoKONTROL2 control change. Returns OSC messages to send."""
        if FADER <= cc < FADER + COLUMNS:
            return self.set_power(cc - FADER, value / 127.0)
        if KNOB <= cc < KNOB + SYSTEMS:
            return self.set_coolant(cc - KNOB, round(value / 127.0 * self.coolant_max))
        if value >= 64 and (SOLO <= cc < SOLO + COLUMNS or REC <= cc < REC + COLUMNS):
            return self.step_coolant(cc & 0x0F, 1 if cc < MUTE else -1)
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


# --- controllers -----------------------------------------------------------------------
#
# A controller profile turns the raw MIDI from one kind of hardware into Bridge actions,
# and turns game state into MIDI for that hardware (LEDs, or motorised faders).
#
#   handle_batch(bridge, messages, now) -> OSC messages to send to the game
#   output(bridge, now)                 -> MIDI messages to send to the controller
#   shutdown()                          -> MIDI messages to send on exit


class NanoKontrol2:
    """Korg nanoKONTROL2 in CC mode: faders, knobs, S/R buttons, S/M/R heat LEDs."""
    name = "nanoKONTROL2"
    default_device = "nanoKONTROL2"
    default_channel = 0

    def __init__(self, channel=None, monitor=False):
        self.channel = self.default_channel if channel is None else channel
        self.monitor = monitor
        self.lit = {}

    def handle_batch(self, bridge, messages, now):
        out, latest = [], {}
        for data in messages:
            if self.monitor:
                print("  MIDI " + " ".join(f"{b:02X}" for b in data))
            if len(data) != 3 or data[0] & 0xF0 != 0xB0:
                continue
            cc, value = data[1], data[2]
            if value >= 64 and (SOLO <= cc < SOLO + COLUMNS or REC <= cc < REC + COLUMNS):
                out += bridge.midi(cc, value)       # every press counts
            else:
                latest[cc] = value                  # a swept fader: only the last value matters
        for cc, value in latest.items():
            out += bridge.midi(cc, value)
        return out

    def output(self, bridge, now):
        msgs = []
        for cc, on in bridge.leds(now).items():
            if self.lit.get(cc) != on:
                self.lit[cc] = on
                msgs.append([0xB0 | self.channel, cc, 127 if on else 0])
        return msgs

    def shutdown(self):
        msgs = [[0xB0 | self.channel, cc, 0] for cc, on in self.lit.items() if on]
        self.lit = {cc: False for cc in self.lit}
        return msgs


class NrpnDecoder:
    """Reassembles NRPN messages (CC 99, 98, 6, 38) into (channel, parameter, value).

    The value is 14-bit when a data-entry LSB (CC 38) follows the MSB (CC 6). A CC 6 with
    no CC 38 after it is treated as 7-bit (MSB << 7) once something else arrives or
    `flush` finds it older than `max_age` seconds.
    """

    def __init__(self, max_age=0.02):
        self.max_age = max_age
        self.state = {}

    def _flush_one(self, ch, s, out):
        if s["pending"] is not None:
            param, msb, _t = s["pending"]
            out.append((ch, param, msb << 7))
            s["pending"] = None

    def feed(self, data, now):
        out = []
        if len(data) != 3 or data[0] & 0xF0 != 0xB0:
            return out
        ch, cc, v = data[0] & 0x0F, data[1], data[2]
        s = self.state.setdefault(ch, {"msb": None, "lsb": None, "pending": None})
        if cc in (99, 98, 6):
            self._flush_one(ch, s, out)
        if cc == 99:
            s["msb"] = v
        elif cc == 98:
            s["lsb"] = v
        elif cc == 6 and s["msb"] is not None and s["lsb"] is not None:
            s["pending"] = ((s["msb"] << 7) | s["lsb"], v, now)
        elif cc == 38 and s["pending"] is not None:
            param, msb, _t = s["pending"]
            out.append((ch, param, (msb << 7) | v))
            s["pending"] = None
        return out

    def flush(self, now):
        out = []
        for ch, s in self.state.items():
            if s["pending"] is not None and now - s["pending"][2] >= self.max_age:
                self._flush_one(ch, s, out)
        return out


def nrpn_messages(channel, param, value):
    """The four CCs that set NRPN `param` to the 14-bit `value`."""
    st = 0xB0 | channel
    value = max(0, min(16383, int(value)))
    return [[st, 99, (param >> 7) & 0x7F], [st, 98, param & 0x7F],
            [st, 6, (value >> 7) & 0x7F], [st, 38, value & 0x7F]]


def _relative(value):
    """A 14-bit two's-complement step: 1 -> +1, 16383 -> -1."""
    return value - 16384 if value >= 8192 else value


class StudioMix:
    """Peavey StudioMix: nine motorised faders, buttons and endless encoders, all as NRPNs
    on MIDI channel 16 (0-based 15).

    Numbers from the community's reverse engineering (Art Hunkins' StudioMix.txt, and a
    Bome forum thread where sending a fader's own NRPN back to the StudioMix moved it):

        faders 1-8      NRPN 3500-3507, absolute, 0..~16000
        master fader    NRPN 4503
        channel buttons NRPN 2500-2507   press = 1, release = 16383 (-1)
        master button   NRPN 4502
        encoders        not published - find them with --monitor, then set
                        coolant_encoders in cmk.ini

    Layout:
        fader 1-8               power to control 1-8; the motor follows the game, so a
                                slider dragged on the engineering screen moves the fader
        channel button 1-8      +1 coolant to that fader's system
        master button + channel -1 coolant to that fader's system
        coolant_encoders        4 encoders (when configured): coolant on system 0-3

    While a fader is being moved by hand, motor moves for it are held off for `holdoff`
    seconds, so the motor never fights the hand and the game's echo of older values
    cannot pull the fader back.
    """
    name = "StudioMix"
    default_device = None           # it sits behind a MIDI interface; any name will do
    default_channel = 15
    FADER = 3500
    MASTER_FADER = 4503
    CHANNEL_BUTTON = 2500
    MASTER_BUTTON = 4502

    def __init__(self, channel=None, fader_max=16000, coolant_encoders=None, holdoff=1.0,
                 monitor=False):
        self.channel = self.default_channel if channel is None else channel
        self.fader_max = int(fader_max)
        self.encoders = list(coolant_encoders or [])[:SYSTEMS]
        self.holdoff = float(holdoff)
        self.monitor = monitor
        self.tolerance = max(1, self.fader_max // 200)      # half a percent of travel
        self.decoder = NrpnDecoder()
        self.motor = {}         # col -> where we believe the fader is (raw units)
        self.touched = {}       # col -> last time a hand moved it
        self.sent = {}          # col -> (raw, time) of the last motor command
        self.master_held = False

    def handle_batch(self, bridge, messages, now):
        nrpns = []
        for data in messages:
            nrpns += self.decoder.feed(data, now)
        nrpns += self.decoder.flush(now)
        out, latest = [], {}
        for ch, param, value in nrpns:
            if self.monitor:
                print(f"  NRPN {param} = {value}  (channel {ch + 1})")
            if ch != self.channel:
                continue
            if self.FADER <= param < self.FADER + COLUMNS:
                col = param - self.FADER
                sent = self.sent.get(col)
                if sent and now - sent[1] < 0.5 and abs(value - sent[0]) <= self.tolerance:
                    continue            # the fader reporting its own motor move
                self.motor[col] = value
                self.touched[col] = now
                latest[col] = value
            elif param == self.MASTER_BUTTON:
                self.master_held = value == 1
            elif self.CHANNEL_BUTTON <= param < self.CHANNEL_BUTTON + COLUMNS and value == 1:
                out += bridge.step_coolant(param - self.CHANNEL_BUTTON, -1 if self.master_held else 1)
            elif param in self.encoders:
                sysi = self.encoders.index(param)
                out += bridge.set_coolant(sysi, bridge.coolant[sysi] + _relative(value))
        for col, value in latest.items():
            out += bridge.set_power(col, value / self.fader_max)
        return out

    def output(self, bridge, now):
        msgs = []
        for col, name in enumerate(bridge.controls[:COLUMNS]):
            if name not in bridge.power:
                continue
            if now - self.touched.get(col, -1e9) < self.holdoff:
                continue
            frac = max(0.0, min(1.0, bridge.power[name] / bridge.power_max))
            target = round(frac * self.fader_max)
            current = self.motor.get(col)
            if current is not None and abs(current - target) <= self.tolerance:
                continue
            msgs += nrpn_messages(self.channel, self.FADER + col, target)
            self.motor[col] = target
            self.sent[col] = (target, now)
        return msgs

    def shutdown(self):
        return []                   # faders stay where they are


CONTROLLERS = {"nanokontrol2": NanoKontrol2, "studiomix": StudioMix}


def make_controller(args):
    kind = (args.controller or "nanokontrol2").lower()
    if kind == "studiomix":
        encoders = [int(x) for x in str(args.coolant_encoders or "").replace(" ", "").split(",") if x]
        return StudioMix(channel=args.channel, fader_max=args.fader_max,
                         coolant_encoders=encoders, monitor=args.monitor)
    return NanoKontrol2(channel=args.channel, monitor=args.monitor)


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


_GENERIC_PORTS = ("through", "wavetable", "rtmidi", "microsoft gs")


def _pick_port(midi, want):
    """A port by number or name; with no name, the first port that isn't a built-in one."""
    if want:
        return _find_port(midi, want)
    for i, name in enumerate(midi.get_ports()):
        if not any(g in name.lower() for g in _GENERIC_PORTS):
            return i
    return None


def run(args):
    rtmidi = _rtmidi()
    controller = make_controller(args)
    device = args.device or controller.default_device
    midi_in, midi_out = rtmidi.MidiIn(), rtmidi.MidiOut()
    pin = _pick_port(midi_in, args.midi_in or device)
    if pin is None:
        list_ports()
        sys.exit(f"No MIDI input matching {args.midi_in or device or 'a controller'!r}. "
                 "Set device, or midi_in and midi_out, in cmk.ini (see the list above).")
    midi_in.open_port(pin)
    print(f"Controller: {controller.name}")
    print(f"MIDI in:  {midi_in.get_ports()[pin]}")
    pout = _pick_port(midi_out, args.midi_out or device)
    if pout is not None:
        midi_out.open_port(pout)
        print(f"MIDI out: {midi_out.get_ports()[pout]}")
    else:
        print("MIDI out: none found - no LEDs or motors")
        midi_out = None

    bridge = Bridge(controls=args.controls.split(",") if args.controls else None,
                    power_max=args.power_max, coolant_max=args.coolant_max)
    link = Link(bridge, args.host, args.port, args.slot)
    print(f"Cosmos:   {args.host}:{args.port}" + (f" (ship slot {args.slot})" if args.slot else ""))
    if args.monitor:
        print("Monitor:  printing every control as it arrives - move one at a time")

    started = time.monotonic()
    warned = said_hello = False
    shown_controls = None

    def send_midi(msgs):
        if midi_out is not None:
            for m in msgs:
                midi_out.send_message(m)

    def all_off():
        send_midi(controller.shutdown())
    _on_close.append(all_off)

    try:
        while True:
            now = time.monotonic()
            link.poll(now, timeout=0.005)

            messages = []
            while True:
                msg = midi_in.get_message()
                if msg is None:
                    break
                messages.append(msg[0])
            for address, a in controller.handle_batch(bridge, messages, now):
                link.send(address, *a)
                if args.verbose:
                    print(f"  {address} {a[0]}")

            send_midi(controller.output(bridge, now))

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
    p.add_argument("--controller", choices=sorted(CONTROLLERS), default="nanokontrol2",
                   help="which controller (default nanokontrol2)")
    p.add_argument("--device", help="MIDI port name to look for (default: nanoKONTROL2, or for "
                                    "studiomix the first MIDI interface found)")
    p.add_argument("--midi-in", help="MIDI input port: number or name (overrides --device)")
    p.add_argument("--midi-out", help="MIDI output port for LEDs: number or name (overrides --device)")
    p.add_argument("--channel", type=int, help="MIDI channel, 0-15 (default 0 for nanoKONTROL2, "
                                                "15 = channel 16 for StudioMix)")
    p.add_argument("--fader-max", type=int, default=16000,
                   help="StudioMix: raw value at the top of a fader (default 16000)")
    p.add_argument("--coolant-encoders", help="StudioMix: NRPNs of four encoders for coolant on "
                                              "systems 0-3, e.g. 3000,3001,3002,3003 (find them with --monitor)")
    p.add_argument("--monitor", action="store_true", help="print every MIDI message from the controller")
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
    for flag in ("list", "verbose", "monitor"):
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
