"""Synthetic timing, capture and OCR tests. Never reads a desktop or sends input."""
import base64
from io import BytesIO
from types import SimpleNamespace as Box
import unittest
from unittest.mock import Mock, patch
import zlib

import numpy as np

from desktop import Mouse, Screen
from driver import Live, component_hit, steady
from guided import Click, same_title
from launch_options import command, defaults, validated
from ocr import Stop, WindowsOCR
from shop import args_for
from single import hud_probe, step_frame
from vision import Amount, confirm_title, digit_table, exact_digits, read_gold, read_numbers


class QuickClicks(unittest.TestCase):
    def setUp(self):
        self.before = np.zeros((300, 400, 3), np.uint8)
        self.after = self.before.copy()
        self.after[205:265, 100:130] = 210
        self.layout = dict(size=[400, 300], inventory=(100, 205, 90, 60),
                           backpack=(100, 268, 90, 24), wallet=(300, 210, 88, 28),
                           park=(20, 20))
        self.rect = hud_probe(self.layout, [self.layout["wallet"]])
        self.port = Box(check=Mock(), click=Mock(), wait=Mock(), rapid=True,
                        layout=self.layout, mouse=Mock(auto_park=True),
                        screen=Mock(), get_frame=Mock())
        self.cfg = dict(fast=True, rapid=True, limits={"wait_seconds": 1})

    def piece(self, image):
        x, y, w, h = self.rect
        return image[y:y+h, x:x+w].copy()

    def perform(self, click=Click("test", 140, 80)):
        return step_frame(self.port, self.cfg, click, self.before)

    def test_stale_hud_then_two_matching_observations(self):
        self.port.screen.capture_region.side_effect = [self.piece(self.before), self.piece(self.after)]
        self.port.get_frame.return_value = self.after
        with patch("single.time.monotonic", return_value=0):
            self.assertIs(self.perform(), self.after)
        self.assertEqual(self.port.screen.capture_region.call_count, 2)
        self.port.get_frame.assert_called_once()
        self.port.click.assert_called_once()

    def test_transition_across_backends_needs_another_full_frame(self):
        self.port.screen.capture_epoch = 0
        self.port.screen.capture_region.return_value = self.piece(self.after)
        def fallback():
            self.port.screen.capture_epoch = 1
            return self.after
        self.port.get_frame.side_effect = fallback
        self.assertIs(self.perform(), self.after)
        self.assertEqual(self.port.get_frame.call_count, 2)
        self.port.click.assert_called_once()

    def test_partial_transition_is_never_enough(self):
        intermediate = self.after.copy()
        intermediate[205:265, 100:130] = 90
        self.port.screen.capture_region.return_value = self.piece(intermediate)
        self.port.get_frame.side_effect = [self.after.copy(), self.after]
        self.assertIs(self.perform(), self.after)
        self.assertEqual(self.port.get_frame.call_count, 2)
        self.port.click.assert_called_once()

    def test_check_entire_shop_even_when_hud_changes(self):
        self.port.screen.capture_region.return_value = self.piece(self.after)
        self.port.get_frame.side_effect = Stop("obscured shop")
        with self.assertRaisesRegex(Stop, "obscured shop"):
            self.perform()
        self.port.click.assert_called_once()

    def test_late_menu_takes_a_full_frame_and_never_double_clicks(self):
        # HUD remains stale until the periodic full check after 75 ms.
        self.port.screen.capture_region.return_value = self.piece(self.before)
        menu = self.before.copy()
        menu[139:180, 240:269] = 200
        self.port.get_frame.side_effect = [menu.copy(), menu]
        action = Click("menu", 115, 220, "right", source_rect=(100, 205, 30, 30))
        with patch("single.time.monotonic", side_effect=[0, .01, .01, .09, .09, .09, .11, .11]):
            self.assertIs(self.perform(action), menu)
        self.port.screen.capture_region.assert_called_once()
        self.port.click.assert_called_once()

    def test_unknown_hud_or_timeout_cannot_reissue_input(self):
        for malformed in (False, True):
            self.port.click.reset_mock()
            self.port.screen.capture_region.return_value = (
                self.after if malformed else self.piece(self.before))
            with patch("single.time.monotonic", side_effect=[0, .01, .01, 2]), self.assertRaises(Stop):
                self.perform()
            self.port.click.assert_called_once()
            self.port.get_frame.assert_not_called()

    def test_emergency_stop_in_poll_loop(self):
        self.port.screen.capture_region.return_value = self.piece(self.before)
        self.port.wait.side_effect = Stop("escape")
        with self.assertRaisesRegex(Stop, "escape"):
            self.perform()
        self.port.click.assert_called_once()
        self.port.get_frame.assert_not_called()

    def test_no_hud_probe_on_other_layouts_or_when_disabled(self):
        self.assertIsNone(hud_probe(self.layout, [(3, 5, 3, 3)]))
        self.assertIsNone(hud_probe({}, []))
        self.cfg["rapid"] = False
        self.port.get_frame.side_effect = [self.after.copy(), self.after]
        self.assertIs(self.perform(), self.after)
        self.port.screen.capture_region.assert_not_called()

    def test_native_probe_is_clipped_and_checks_focus_twice(self):
        camera = Mock()
        camera.grab.return_value = np.zeros((10, 11, 4), np.uint8)
        screen = Box(check=Mock(), area=(17, 30, 400, 300), _region_camera=camera)
        self.assertEqual(Screen.capture_region(screen, (30, 10, 11, 10)).shape, (10, 11, 3))
        camera.grab.assert_called_once_with((47, 40, 58, 50))
        self.assertEqual(screen.check.call_count, 2)
        for rect in [(-1, 0, 1, 1), (200, 20, 201, 2), (1, 2, 3, 0)]:
            with self.assertRaises(Stop):
                Screen.capture_region(screen, rect)
        self.assertEqual(camera.grab.call_count, 1)

    def test_high_resolution_wait_keeps_cancellation_checks(self):
        port = Box(check=Mock())
        with patch("driver.time.perf_counter", side_effect=[0, 0, .002]), \
                patch("driver.time.sleep") as sleep:
            Live.wait(port, .002)
        sleep.assert_called_once_with(.002)
        self.assertEqual(port.check.call_count, 2)

    def test_interruption_always_releases_mouse(self):
        u = Mock()
        u.WindowFromPoint.return_value = 123
        mouse = Box(check=Mock(), expected=(100, 80), u=u, screen=Box(hwnd=123), hold_seconds=.008)
        with patch("desktop.time.sleep", side_effect=Stop("escape")), self.assertRaises(Stop):
            Mouse.click(mouse, "right")
        self.assertEqual([call.args[0] for call in u.mouse_event.call_args_list], [8, 16])

    def test_legacy_preferences_and_opt_out(self):
        old = defaults()
        old.pop("rapid")
        self.assertTrue(validated(old)["rapid"])
        args = command(old)
        self.assertIn("--rapid", args)
        self.assertIn("--dry-run", args)
        self.assertNotIn("--confirm", args)
        slower = command(dict(old, rapid=False))
        self.assertNotIn("--rapid", slower)
        self.assertIn("--fast", slower)
        self.assertTrue(args_for(["scan", "--rapid", "--column", "1"]).fast)
        with self.assertRaises(ValueError):
            validated(dict(old, rapid="yes"))


class FastRecognition(unittest.TestCase):
    def test_exact_masks_include_each_digit_at_each_size(self):
        coverage = set()
        for (size, h, w, packed), digit in digit_table().items():
            if digit is None:
                continue
            bits = np.unpackbits(np.frombuffer(packed, dtype=np.uint8))[:h*w]
            glyph = np.pad(bits.reshape(h, w), 2)
            self.assertEqual(exact_digits(glyph, size, 1), digit)
            self.assertIsNone(exact_digits(glyph[2:], size, 1))
            self.assertIsNone(exact_digits(glyph, size, 2))
            coverage.add((size, digit))
        self.assertEqual(coverage, {(size, str(d)) for size in (15, 17, 25) for d in range(10)})

    def test_unknown_glyph_rechecks_whole_price(self):
        image = np.zeros((15, 16), np.uint8)
        image[1:-1, 1:3] = 1
        image[1:-1, 6:8] = 1
        self.assertIsNone(exact_digits(image, 15, 2))
        ocr = Mock()
        ocr.batch.return_value = {"other": "14"}
        pieces = {"ok": Amount(image, 2, True, "24"), "other": Amount(image, 2, True)}
        self.assertEqual(read_numbers(ocr, pieces), {"ok": "24", "other": "14"})
        ocr.batch.assert_called_once_with("en-US", {"other": image})

    def test_even_one_exact_label_cannot_override_both_balances(self):
        frame = np.zeros((100, 240, 3), np.uint8)
        layout = dict(wallet=(0, 0, 181, 42), money=(0, 50, 177, 42))
        ocr = Mock()
        ocr.batch.return_value = {"money": "110"}
        with patch("vision.amount", side_effect=[Amount(frame, 3, True, "100"), Amount(frame, 3, True)]):
            with self.assertRaises(Stop):
                read_gold(frame, layout, ocr)
        self.assertEqual(ocr.batch.call_count, 1)

    def test_exact_component_location_must_be_unique(self):
        strip = np.zeros((974, 347, 3), np.uint8)
        image = np.random.default_rng(1).integers(0, 256, (59, 296, 3), np.uint8)
        strip[238:297, 9:305] = image
        with patch("driver.card_bounds", return_value=[(229, 309), (325, 405)]), \
                patch("driver.unique_hit", side_effect=Stop("fallback")):
            self.assertEqual(component_hit(strip, image, 229), (9, 238))
            strip[334:393, 9:305] = image
            with self.assertRaises(Stop):
                component_hit(strip, image, 229)
            strip[238:297, 9:305] = 0
            with self.assertRaisesRegex(Stop, "fallback"):
                component_hit(strip, image, 229)

    def test_transient_rim_uses_full_unique_search(self):
        strip = np.zeros((974, 347, 3), np.uint8)
        image = np.random.default_rng(7).integers(5, 220, (59, 296, 3), np.uint8)
        strip[333:392, 9:305] = image
        with patch("driver.card_bounds", side_effect=Stop("missing rim")):
            self.assertEqual(component_hit(strip, image, 326), (9, 333))
            strip[560:619, 9:305] = image
            with self.assertRaises(Stop):
                component_hit(strip, image, 326)

    def test_owned_row_shrink_preserves_original_button_identity(self):
        strip = np.zeros((974, 347, 3), np.uint8)
        image = np.random.default_rng(3).integers(5, 220, (59, 296, 3), np.uint8)
        strip[333:392, 9:305] = image + 2
        with patch("driver.card_bounds", return_value=[(229, 308), (324, 528)]), \
                patch("driver.unique_hit", side_effect=Stop("fallback")):
            self.assertEqual(component_hit(strip, image, 326), (9, 333))
            strip[333:392, 9:305] = image + 15
            with self.assertRaisesRegex(Stop, "fallback"):
                component_hit(strip, image, 326)

    def test_last_digit_of_discounted_price_checked_again_on_hover(self):
        original = np.zeros((974, 347, 3), np.uint8)
        changed = original.copy()
        changed[272:286, 216:222] = 220
        layout = dict(columns=[(0, 0, 347, 974)], wallet=(0, 600, 50, 20),
                      hero=(0, 640, 70, 40), inventory=(0, 690, 60, 60),
                      backpack=(0, 750, 60, 24))
        mouse = Mock(auto_park=True)
        port = Live(dict(fast=True, rapid=True, layout=layout), Mock(), Mock(), Mock(), mouse)
        port.get_frame = Mock(side_effect=[original, changed])
        values = [Amount(original, 4, True, text) for text in ("1326", "1328")]
        with patch("driver.amount", side_effect=values) as read, self.assertRaises(Stop):
            port.click((46, 267), "left", original)
        self.assertEqual(read.call_count, 2)
        mouse.click.assert_not_called()

    def test_small_changes_cannot_hide_in_large_roi(self):
        frame = np.zeros((368, 347, 3), np.uint8)
        changed = frame.copy()
        changed[201:211, 180:187, 2] = 220
        self.assertFalse(steady(frame, changed))
        self.assertTrue(steady(frame, frame.copy()))

    def test_title_cache_ignores_only_faint_background_motion(self):
        plate = np.full((44, 347, 3), 55, np.uint8)
        plate[11:33, 143:175] = 216
        flicker = plate.copy()
        flicker[3:10, 16:52] += 6
        self.assertTrue(same_title(plate, flicker))
        for y, x in [(11, 144), (10, 143), (32, 174)]:
            touched = flicker.copy()
            touched[y, x] -= 1
            self.assertFalse(same_title(plate, touched))
        flicker[:, 220:270] = 175
        self.assertFalse(same_title(plate, flicker))

    def test_disputed_headers_require_consensus_within_same_column(self):
        plate = np.zeros((44, 347, 3), np.uint8)
        ocr = Mock()
        ocr.batch.return_value = {0: "Vanguard", 1: "VANGUARD", 2: "?"}
        self.assertEqual(confirm_title(plate, ocr, "Vanguar?", "?"), "Vanguard")
        with self.assertRaises(Stop):
            confirm_title(plate, ocr, "Vanguard", "Bracer")
        ocr.batch.return_value = {0: "?", 1: "Vanguard", 2: "?"}
        with self.assertRaises(Stop):
            confirm_title(plate, ocr, "?", "??")

    def test_ocr_transfer_is_lossless_for_atlases_and_small_tiles(self):
        for size in (64, 128, 240):
            pipe = BytesIO()
            worker = Box(proc=Box(stdin=pipe), _wait=lambda: '{"words":[]}')
            source = np.random.default_rng(2).integers(0, 256, (size, size), np.uint8)
            self.assertEqual(WindowsOCR._recognize(worker, "en-US", source), [])
            lang, w, h, data = pipe.getvalue().strip().split()
            self.assertEqual((lang, int(w), int(h)), (b"en-US", size, size))
            self.assertEqual(data.startswith(b"!"), source.size >= 16384)
            raw = zlib.decompress(base64.b64decode(data[1:]), -15) if data[:1] == b"!" else base64.b64decode(data)
            self.assertEqual(raw, source.tobytes())
