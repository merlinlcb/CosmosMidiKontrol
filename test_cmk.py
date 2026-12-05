"""Tests for cmk.py.

    python3 -m unittest -v test_cmk

The integration test runs the GAME'S OWN OSC listener (sbs_utils procedural/osc.py) over
cosmos_dev's mock engine and drives it through cmk's Link. It needs the game's library
source and a Cosmos install; it is skipped when they are not found. Point it at them with
    COSMOS_LIB=<folder holding sbs_utils/ and cosmos_dev/>  COSMOS_DIR=<Cosmos install>
"""
import os
import sys
import time
import unittest

import cmk


class Codec(unittest.TestCase):
    def test_round_trip(self):
        data = cmk.osc_encode("/eng/power/beam", 1.5, 3, "x", True, None)
        [(addr, args)] = cmk.osc_decode(data)
        self.assertEqual(addr, "/eng/power/beam")
        self.assertEqual(args, [1.5, 3, "x", True, None])

    def test_bundle(self):
        a, b = cmk.osc_encode("/a", 1), cmk.osc_encode("/b", 2)
        import struct
        bundle = b"#bundle\0" + b"\0" * 8 + struct.pack(">i", len(a)) + a + struct.pack(">i", len(b)) + b
        self.assertEqual(cmk.osc_decode(bundle), [("/a", [1]), ("/b", [2])])


class BridgeLogic(unittest.TestCase):
    def setUp(self):
        self.b = cmk.Bridge()

    def test_fader_sets_power(self):
        self.assertEqual(self.b.midi(cmk.FADER + 0, 127), [("/eng/power/beam", [3.0])])
        self.assertEqual(self.b.midi(cmk.FADER + 7, 0), [("/eng/power/rear_shield", [0.0])])
        [(addr, [v])] = self.b.midi(cmk.FADER + 2, 42)
        self.assertEqual(addr, "/eng/power/impulse")
        self.assertAlmostEqual(v, 0.992, places=3)

    def test_knob_sets_coolant(self):
        self.assertEqual(self.b.midi(cmk.KNOB + 3, 127), [("/eng/coolant/3", [8])])
        self.assertEqual(self.b.midi(cmk.KNOB + 1, 0), [("/eng/coolant/1", [0])])
        self.assertEqual(self.b.midi(cmk.KNOB + 5, 127), [])      # knobs 5-8 unused

    def test_buttons_step_coolant_of_the_columns_system(self):
        self.b.osc("/eng/coolant/3", [2])
        # column 7 is FRONT SHIELD -> system 3
        self.assertEqual(self.b.midi(cmk.SOLO + 6, 127), [("/eng/coolant/3", [3])])
        self.assertEqual(self.b.midi(cmk.REC + 7, 127), [("/eng/coolant/3", [2])])
        self.assertEqual(self.b.midi(cmk.SOLO + 6, 0), [])         # release does nothing
        self.b.osc("/eng/coolant/0", [0])
        self.assertEqual(self.b.midi(cmk.REC + 0, 127), [("/eng/coolant/0", [0])])  # floor

    def test_heat_leds(self):
        self.b.osc("/state/heat/1", [0.45])      # engines: columns 3-5
        leds = self.b.leds(0.0)
        self.assertEqual([leds[cmk.REC + c] for c in range(8)], [0, 0, 1, 1, 1, 0, 0, 0])
        self.assertEqual([leds[cmk.MUTE + c] for c in range(8)], [0, 0, 1, 1, 1, 0, 0, 0])
        self.assertFalse(any(leds[cmk.SOLO + c] for c in range(8)))

    def test_overheat_blinks(self):
        self.b.osc("/state/heat/0", [0.9])
        on, off = self.b.leds(0.0), self.b.leds(cmk.BLINK * 1.5)
        self.assertTrue(on[cmk.SOLO] and on[cmk.MUTE] and on[cmk.REC])
        self.assertFalse(off[cmk.SOLO] or off[cmk.MUTE] or off[cmk.REC])

    def test_learns_controls_from_a_full_resend_only(self):
        self.b.start_learning()
        for name in ("impulse", "warp", "front_shield"):
            self.b.osc(f"/eng/power/{name}", [1.0])
        self.b.osc("/state/heat/0", [0.0])
        self.assertEqual(self.b.controls, ["impulse", "warp", "front_shield"])
        # a later single change must not shrink the list
        self.b.osc("/eng/power/warp", [2.0])
        self.b.osc("/state/heat/0", [0.1])
        self.assertEqual(self.b.controls, ["impulse", "warp", "front_shield"])
        self.assertEqual(self.b.midi(cmk.FADER + 3, 127), [])      # no 4th control

    def test_pinned_controls_are_kept(self):
        b = cmk.Bridge(controls=["Front Shield", "beam"])
        b.start_learning()
        b.osc("/eng/power/warp", [1.0])
        b.osc("/state/heat/0", [0.0])
        self.assertEqual(b.controls, ["front_shield", "beam"])

    def test_system_of(self):
        self.assertEqual(cmk.system_of("FRONT SHIELD"), 3)
        self.assertEqual(cmk.system_of("Jump Drive"), 1)
        self.assertIsNone(cmk.system_of("mystery"))


class SettingsFile(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.dir = tempfile.TemporaryDirectory()
        self.ini = os.path.join(self.dir.name, "cmk.ini")

    def tearDown(self):
        self.dir.cleanup()

    def args_for(self, text, argv=()):
        """Parse like main() does, stopping before any MIDI is opened."""
        with open(self.ini, "w", encoding="utf-8") as f:
            f.write(text)
        captured = {}
        real_run = cmk.run
        cmk.run = lambda a: captured.setdefault("args", a)
        try:
            cmk._main(["--config", self.ini, *argv])
        finally:
            cmk.run = real_run
        return captured["args"]

    def test_ini_sets_defaults_with_types(self):
        a = self.args_for("[cmk]\nhost = 10.0.0.5\nport = 9001\nslot = 2\npower_max = 2.5\nverbose = yes\n")
        self.assertEqual((a.host, a.port, a.slot, a.power_max, a.verbose), ("10.0.0.5", 9001, 2, 2.5, True))

    def test_command_line_beats_ini(self):
        a = self.args_for("[cmk]\nport = 9001\n", ["--port", "7000"])
        self.assertEqual(a.port, 7000)

    def test_commented_template_is_all_defaults(self):
        with open(os.path.join(os.path.dirname(__file__), "packaging", "cmk.ini"), encoding="utf-8") as f:
            a = self.args_for(f.read())
        self.assertEqual((a.host, a.port, a.device, a.slot), ("127.0.0.1", 8000, "nanoKONTROL2", None))

    def test_missing_file_is_fine(self):
        self.assertEqual(cmk.load_config(self.ini + ".nope"), {})


def _game_lib():
    lib = os.environ.get("COSMOS_LIB") or os.path.expanduser("~/.cache/artemis-ref/1.4.0")
    game = os.environ.get("COSMOS_DIR") or "/run/media/merlin/Repos/Cosmos"
    ok = (os.path.isdir(os.path.join(lib, "sbs_utils", "sbs_utils"))
          and os.path.isdir(os.path.join(lib, "cosmos_dev", "cosmos_dev"))
          and os.path.isdir(os.path.join(game, "data")))
    return (lib, game) if ok else (None, None)


@unittest.skipUnless(_game_lib()[0], "game library / Cosmos install not found")
class AgainstTheGamesListener(unittest.TestCase):
    PORT = 18765

    @classmethod
    def setUpClass(cls):
        lib, game = _game_lib()
        sys.path[:0] = [os.path.join(lib, "cosmos_dev"), os.path.join(lib, "sbs_utils")]
        import cosmos_dev.mock.sbs as sbs
        import sbs_utils.fs as fs
        from sbs_utils.helpers import FrameContext, Context, FakeEvent
        from sbs_utils.procedural.spawn import player_spawn
        from sbs_utils.procedural import osc
        from sbs_utils.procedural.query import get_data_set_value, to_blob
        fs.exe_dir = game
        sbs.create_new_sim()
        FrameContext.context = Context(sbs.sim, sbs, FakeEvent())
        ship = player_spawn(0, 0, 0, "Artemis", "tsn", "tsn_light_cruiser")
        cls.ship = getattr(ship, "id", ship)
        cls.osc, cls.get = osc, staticmethod(get_data_set_value)
        cls.ds = to_blob(cls.ship)
        assert osc.osc_listen(cls.PORT, host="127.0.0.1")

    @classmethod
    def tearDownClass(cls):
        cls.osc.osc_stop()

    def pump(self, link, rounds=4):
        """Alternate the game's update and the bridge's poll, like the real loop."""
        for _ in range(rounds):
            time.sleep(0.02)
            self.osc._osc_tick()
            self.osc._OSC["next_feedback"] = 0.0       # don't wait 200 ms per round
            time.sleep(0.02)
            link.poll(time.monotonic())

    def test_end_to_end(self):
        bridge = cmk.Bridge(controls=None)
        bridge.controls = ["nothing_yet"]               # prove the list is learned
        link = cmk.Link(bridge, "127.0.0.1", self.PORT)
        try:
            self.pump(link)
            self.assertTrue(bridge.connected)
            self.assertEqual(bridge.controls, cmk.DEFAULT_CONTROLS)

            # fader 1 to the top, fader 7 to the bottom, knob 2 to half
            for cc, v in ((cmk.FADER + 0, 127), (cmk.FADER + 6, 0), (cmk.KNOB + 1, 64)):
                for addr, args in bridge.midi(cc, v):
                    link.send(addr, *args)
            self.pump(link)
            self.assertAlmostEqual(self.get(self.ship, "eng_control_value", 0), 3.0, places=3)
            self.assertAlmostEqual(self.get(self.ship, "eng_control_value", 6), 0.0, places=3)
            self.assertEqual(self.get(self.ship, "system_coolant_used", 1), 4)

            # the game heats the shields: columns 7-8 light up three LEDs
            self.ds.set("system_cur_heat", 0.65, 3)
            self.pump(link)
            leds = bridge.leds(0.0)
            self.assertTrue(all(leds[base + c] for base in (cmk.SOLO, cmk.MUTE, cmk.REC) for c in (6, 7)))
            self.assertFalse(leds[cmk.REC + 0])

            # S on column 6 (sensors) adds coolant to system 2, R takes it away
            for addr, args in bridge.midi(cmk.SOLO + 5, 127):
                link.send(addr, *args)
            self.pump(link)
            self.assertEqual(self.get(self.ship, "system_coolant_used", 2), 1)
        finally:
            link.close()


if __name__ == "__main__":
    unittest.main()
