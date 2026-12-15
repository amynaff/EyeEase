"""test_gamma.py — the color maths, pinned down.

These cover the pure functions in gamma.py: _planckian, kelvin_to_rgb,
kelvin_to_hex and build_ramp. Nothing here touches a display; the OS calls
in GammaController need real hardware and are listed as manual checks in
the README instead.

The point of testing this layer is that its failures are silent. A ramp
with a rounding error, an off-by-one at the top of the scale, or a blue
curve that creeps back up at the warm end doesn't crash and doesn't log —
the screen just looks slightly wrong, and nobody files a bug for slightly
wrong. Every assertion below is something that would otherwise only be
caught by someone noticing their screen looked off.
"""

import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from gamma import (  # noqa: E402
    GammaController,
    KELVIN_MAX,
    KELVIN_MIN,
    KELVIN_NEUTRAL,
    PAPER_BLACK_FLOOR,
    RAMP_SIZE,
    _planckian,
    build_ramp,
    kelvin_to_hex,
    kelvin_to_rgb,
)

# The slider, sampled finely enough to catch a kink in a curve.
SLIDER = [KELVIN_MIN + i * 25 for i in range((KELVIN_MAX - KELVIN_MIN) // 25 + 1)]


class TestPlanckian(unittest.TestCase):
    """The blackbody approximation itself."""

    def test_channels_stay_in_range_across_the_whole_domain(self):
        # Well beyond the slider, because _planckian clamps its input and the
        # clamp is the thing being checked.
        for kelvin in [0, 500, 1000, 1200, 1900, 2700, 4000, 6500, 10000, 40000, 99999]:
            r, g, b = _planckian(kelvin)
            for name, value in (("red", r), ("green", g), ("blue", b)):
                self.assertGreaterEqual(value, 0.0, f"{name} negative at {kelvin}K")
                self.assertLessEqual(value, 255.0, f"{name} over 255 at {kelvin}K")

    def test_red_is_saturated_across_the_entire_slider(self):
        # Below ~6600K the red channel pins at 255. build_ramp relies on this:
        # it's why warming the screen never dims red, only bends green and blue.
        for kelvin in SLIDER:
            self.assertEqual(_planckian(kelvin)[0], 255.0, f"red not full at {kelvin}K")

    def test_blue_is_exactly_zero_at_and_below_the_documented_floor(self):
        for kelvin in [1000, 1200, 1500, 1900]:
            self.assertEqual(_planckian(kelvin)[2], 0.0, f"blue leaked at {kelvin}K")

    def test_no_discontinuity_at_the_1900K_blue_floor(self):
        # The docstring claims the curve "approaches zero smoothly as t nears
        # 19, so this is a floor rather than a cliff". If that stopped being
        # true there'd be a visible jump as the slider crossed 1900K.
        just_above = _planckian(1901)[2]
        self.assertLess(just_above, 1.0, "blue jumps at the 1900K floor")

    def test_the_formula_seam_sits_outside_the_usable_slider(self):
        # _planckian switches to entirely different formulas for red and green
        # at t > 66 (6600K), and Helland's piecewise fit has a small seam
        # there — green jumps by around 3 counts across it. That is harmless
        # only because KELVIN_MAX is 6500, so no slider position can reach it.
        # If the neutral end were ever raised past 6600K, this is the test that
        # should stop it.
        self.assertLess(KELVIN_MAX, 6600, "the slider now reaches the formula seam")

    def test_curves_are_continuous_across_the_whole_slider(self):
        # Within the range people can actually drag, adjacent temperatures must
        # not jump. A step here would feel like a detent in a slider that is
        # supposed to be smooth.
        step = 5
        previous = _planckian(KELVIN_MIN)
        for kelvin in range(KELVIN_MIN + step, KELVIN_MAX + 1, step):
            current = _planckian(kelvin)
            for name, before, after in zip("rgb", previous, current):
                self.assertLess(
                    abs(after - before), 2.0, f"{name} jumps near {kelvin}K"
                )
            previous = current


class TestKelvinToRgb(unittest.TestCase):
    """Normalized multipliers — the layer build_ramp actually consumes."""

    def test_neutral_is_exactly_untouched(self):
        # Not "close to" 1.0. If 6500K tinted even slightly, the app's claim
        # that the neutral end leaves the screen alone would be false, and the
        # auto schedule would sit on a faintly wrong screen all day.
        self.assertEqual(kelvin_to_rgb(KELVIN_NEUTRAL), (1.0, 1.0, 1.0))

    def test_multipliers_stay_within_unit_range(self):
        for kelvin in SLIDER:
            for name, value in zip("rgb", kelvin_to_rgb(kelvin)):
                self.assertGreaterEqual(value, 0.0, f"{name} negative at {kelvin}K")
                self.assertLessEqual(value, 1.0, f"{name} above 1.0 at {kelvin}K")

    def test_red_never_dims_anywhere_on_the_slider(self):
        for kelvin in SLIDER:
            self.assertEqual(kelvin_to_rgb(kelvin)[0], 1.0, f"red dimmed at {kelvin}K")

    def test_warmer_never_raises_green_or_blue(self):
        # Monotonicity is the invariant that makes the slider feel like a
        # slider. A non-monotonic curve would mean dragging further toward
        # "warmer" made the screen cooler somewhere in the middle.
        previous_g, previous_b = 0.0, 0.0
        for kelvin in SLIDER:  # ascending: 1200K -> 6500K
            _, g, b = kelvin_to_rgb(kelvin)
            self.assertGreaterEqual(g, previous_g - 1e-9, f"green dips at {kelvin}K")
            self.assertGreaterEqual(b, previous_b - 1e-9, f"blue dips at {kelvin}K")
            previous_g, previous_b = g, b

    def test_blue_falls_faster_than_green(self):
        # The README's central claim: warmth is the *gap* between the green and
        # blue curves, and closing that gap would turn the evening setting from
        # candlelight into a red darkroom.
        for kelvin in [2000, 2700, 3500, 4000, 5000]:
            _, g, b = kelvin_to_rgb(kelvin)
            self.assertLess(b, g, f"blue not below green at {kelvin}K")
        _, g, b = kelvin_to_rgb(2700)
        self.assertLess(b, g * 0.75, "the 2700K green/blue gap has collapsed")

    def test_clamps_beyond_the_slider_ends(self):
        self.assertEqual(kelvin_to_rgb(-5000), kelvin_to_rgb(1000))
        self.assertEqual(kelvin_to_rgb(99999), kelvin_to_rgb(40000))


class TestBuildRamp(unittest.TestCase):
    """The 256-entry tables handed to the OS."""

    def _all_channels(self, *args, **kwargs):
        return zip("rgb", build_ramp(*args, **kwargs))

    def test_shape(self):
        for name, channel in self._all_channels(2700, 1.0):
            self.assertEqual(len(channel), RAMP_SIZE, f"{name} wrong length")
            for value in channel:
                self.assertIsInstance(value, int, f"{name} has a non-int entry")

    def test_neutral_full_brightness_is_the_identity_ramp(self):
        # 65535 / 255 is exactly 257, so an untouched ramp has an exact
        # closed form. Any rounding drift shows up here as an off-by-one.
        red, green, blue = build_ramp(KELVIN_NEUTRAL, 1.0)
        expected = [i * 257 for i in range(RAMP_SIZE)]
        self.assertEqual(red, expected)
        self.assertEqual(green, expected)
        self.assertEqual(blue, expected)

    def test_entries_stay_inside_16_bit_range(self):
        # These become c_ushort on both platforms. An out-of-range value is a
        # ctypes overflow at the boundary, not a wrong color.
        for kelvin in SLIDER:
            for brightness in (0.15, 0.5, 1.0):
                for name, channel in self._all_channels(kelvin, brightness):
                    self.assertGreaterEqual(min(channel), 0, f"{name} negative")
                    self.assertLessEqual(
                        max(channel), 65535, f"{name} over 16 bits at {kelvin}K"
                    )

    def test_black_stays_black(self):
        for kelvin in SLIDER:
            for brightness in (0.15, 0.5, 1.0):
                for name, channel in self._all_channels(kelvin, brightness):
                    self.assertEqual(channel[0], 0, f"{name} lifts black at {kelvin}K")

    def test_every_ramp_is_monotonic(self):
        # A ramp that dips would posterise: two different input levels mapping
        # to the same or inverted output, visible as banding in gradients.
        for kelvin in SLIDER:
            for brightness in (0.15, 0.4, 1.0):
                for name, channel in self._all_channels(kelvin, brightness):
                    for i in range(1, RAMP_SIZE):
                        self.assertGreaterEqual(
                            channel[i],
                            channel[i - 1],
                            f"{name} dips at index {i} ({kelvin}K, {brightness})",
                        )

    def test_brightness_scales_channels_together(self):
        # Brightness is a dim, not a tint: halving it must not shift the color.
        full_r, full_g, full_b = build_ramp(2700, 1.0)
        half_r, half_g, half_b = build_ramp(2700, 0.5)
        top = RAMP_SIZE - 1
        for name, full, half in (
            ("red", full_r, half_r),
            ("green", full_g, half_g),
            ("blue", full_b, half_b),
        ):
            self.assertAlmostEqual(
                half[top] / full[top], 0.5, places=3, msg=f"{name} scaled unevenly"
            )

    def test_clamps_out_of_range_arguments(self):
        self.assertEqual(build_ramp(500, 1.0), build_ramp(KELVIN_MIN, 1.0))
        self.assertEqual(build_ramp(99999, 1.0), build_ramp(KELVIN_MAX, 1.0))
        self.assertEqual(build_ramp(2700, -1.0), build_ramp(2700, 0.15))
        self.assertEqual(build_ramp(2700, 5.0), build_ramp(2700, 1.0))


class TestZeroBlue(unittest.TestCase):
    """The switch that promises literal zeros."""

    def test_blue_is_every_entry_zero(self):
        # "Nothing here depends on where a curve happens to land, and no later
        # rounding can put a count of blue back" — the whole promise of the
        # switch, so it's asserted on all 256 entries rather than a sample.
        for brightness in (0.15, 0.5, 1.0):
            _, _, blue = build_ramp(KELVIN_NEUTRAL, brightness, zero_blue=True)
            self.assertEqual(set(blue), {0}, f"blue survived at brightness {brightness}")

    def test_blue_is_zeroed_defensively_not_just_because_the_curve_says_so(self):
        # At KELVIN_MIN the blackbody curve already returns blue = 0, so simply
        # deleting the explicit `kb = 0.0` in build_ramp leaves every other
        # assertion in this file passing. That makes the guard invisible to
        # tests exactly where it matters most — it exists so the promise holds
        # even if the curve, the pinned temperature, or the rounding changes.
        #
        # So: feed build_ramp a curve that does return blue, and require zeros
        # anyway. This is the only test here that fails if the guard is removed.
        leaky = lambda kelvin: (1.0, 1.0, 1.0)  # noqa: E731
        with mock.patch("gamma.kelvin_to_rgb", side_effect=leaky):
            _, _, blue = build_ramp(KELVIN_MIN, 1.0, zero_blue=True)
        self.assertEqual(set(blue), {0}, "blue survived a curve that returned blue")

    def test_a_leaky_curve_would_otherwise_show_up(self):
        # Guards the test above from quietly becoming vacuous: the same patched
        # curve must produce blue when zero_blue is off, or the assertion there
        # proves nothing.
        leaky = lambda kelvin: (1.0, 1.0, 1.0)  # noqa: E731
        with mock.patch("gamma.kelvin_to_rgb", side_effect=leaky):
            _, _, blue = build_ramp(KELVIN_MIN, 1.0, zero_blue=False)
        self.assertNotEqual(set(blue), {0})

    def test_temperature_is_pinned_regardless_of_what_was_asked_for(self):
        # The slider grays out in the UI while this mode is on; this is the
        # matching guarantee underneath, so a stale slider value can't leak in.
        pinned = build_ramp(KELVIN_MIN, 1.0, zero_blue=True)
        for kelvin in [KELVIN_MIN, 2700, 4000, KELVIN_NEUTRAL, 99999]:
            self.assertEqual(
                build_ramp(kelvin, 1.0, zero_blue=True), pinned, f"{kelvin}K leaked in"
            )

    def test_green_comes_down_with_it(self):
        # Zeroing blue at 6500K would leave a sickly green-white. Pinning to
        # KELVIN_MIN is what makes the result read as candle-amber, and this
        # is the assertion that notices if the pinning is ever dropped.
        _, green, _ = build_ramp(KELVIN_NEUTRAL, 1.0, zero_blue=True)
        top = RAMP_SIZE - 1
        self.assertLess(green[top] / 65535, 0.5, "green left too high to read as amber")

    def test_red_still_leads(self):
        red, green, _ = build_ramp(KELVIN_NEUTRAL, 1.0, zero_blue=True)
        top = RAMP_SIZE - 1
        self.assertGreater(red[top], green[top], "amber needs red above green")


class TestPaperMode(unittest.TestCase):
    """Contrast compression — black becomes gray, white stays white."""

    TOP = RAMP_SIZE - 1

    def test_off_by_default(self):
        # The whole existing suite runs without passing paper=, so this is
        # what makes those tests evidence about the default path too.
        for kelvin in (KELVIN_MIN, 2700, KELVIN_NEUTRAL):
            for brightness in (0.15, 0.5, 1.0):
                self.assertEqual(
                    build_ramp(kelvin, brightness),
                    build_ramp(kelvin, brightness, paper=False),
                )

    def test_black_is_lifted_off_the_floor(self):
        for name, channel in zip("rgb", build_ramp(KELVIN_NEUTRAL, 1.0, paper=True)):
            self.assertGreater(channel[0], 0, f"{name} left black at zero")

    def test_the_lift_matches_the_documented_floor(self):
        red, _, _ = build_ramp(KELVIN_NEUTRAL, 1.0, paper=True)
        self.assertAlmostEqual(red[0] / 65535, PAPER_BLACK_FLOOR, places=4)

    def test_white_is_untouched(self):
        # Paper mode compresses upward from the floor. If it ever started
        # pulling the top down it would be dimming the screen, which is the
        # brightness slider's job — and the two would fight.
        plain = build_ramp(KELVIN_NEUTRAL, 1.0)
        paper = build_ramp(KELVIN_NEUTRAL, 1.0, paper=True)
        for name, a, b in zip("rgb", plain, paper):
            self.assertEqual(a[self.TOP], b[self.TOP], f"{name} moved white")

    def test_contrast_ratio_lands_near_the_documented_figure(self):
        # The constant is chosen in encoded units but justified in luminance,
        # so this checks the claim the comment actually makes: about 49:1,
        # clearly softer than a panel's 1000:1 and short of paper's 15:1.
        red, _, _ = build_ramp(KELVIN_NEUTRAL, 1.0, paper=True)
        white = (red[self.TOP] / 65535) ** 2.2
        black = (red[0] / 65535) ** 2.2
        self.assertTrue(45 < white / black < 54, f"{white / black:.0f}:1")

    def test_still_monotonic_and_in_range(self):
        for kelvin in SLIDER:
            for brightness in (0.15, 0.5, 1.0):
                for name, channel in zip(
                    "rgb", build_ramp(kelvin, brightness, paper=True)
                ):
                    self.assertGreaterEqual(min(channel), 0, f"{name} negative")
                    self.assertLessEqual(max(channel), 65535, f"{name} over 16 bits")
                    for i in range(1, RAMP_SIZE):
                        self.assertGreaterEqual(
                            channel[i], channel[i - 1], f"{name} dips at {i}"
                        )

    def test_does_not_change_the_tint(self):
        # Contrast and color stay orthogonal: turning paper mode on must not
        # make the screen warmer or cooler, only flatter.
        plain = build_ramp(2700, 1.0)
        paper = build_ramp(2700, 1.0, paper=True)
        for channel in (1, 2):  # green, blue against red
            self.assertAlmostEqual(
                plain[channel][self.TOP] / plain[0][self.TOP],
                paper[channel][self.TOP] / paper[0][self.TOP],
                places=3,
            )

    def test_cannot_put_blue_back_when_zero_blue_is_on(self):
        # The floor is applied before the channel multipliers, so a zero blue
        # multiplier still wins. This is the interaction most likely to break
        # the promise the zero-blue switch makes, so it is asserted directly.
        _, _, blue = build_ramp(KELVIN_NEUTRAL, 1.0, zero_blue=True, paper=True)
        self.assertEqual(set(blue), {0}, "paper mode leaked blue past zero_blue")

    def test_composes_with_brightness(self):
        # Brightness scales what paper mode produced, floor included, so a
        # dimmed paper screen still has a gray black rather than a black one.
        red, _, _ = build_ramp(KELVIN_NEUTRAL, 0.5, paper=True)
        self.assertAlmostEqual(red[0] / 65535, PAPER_BLACK_FLOOR * 0.5, places=4)
        self.assertGreater(red[0], 0)


class TestRedMode(unittest.TestCase):
    """Green to zero — the one setting that leaves the blackbody curve."""

    TOP = RAMP_SIZE - 1

    def test_off_by_default(self):
        # What makes the rest of this file evidence about the normal path.
        for kelvin in (KELVIN_MIN, 2700, KELVIN_NEUTRAL):
            for brightness in (0.15, 0.5, 1.0):
                self.assertEqual(
                    build_ramp(kelvin, brightness),
                    build_ramp(kelvin, brightness, red=False),
                )

    def test_green_is_every_entry_zero(self):
        # Asserted on all 256 entries rather than a sample, for the same
        # reason zero_blue is: it's a promise, not a tendency.
        for kelvin in (KELVIN_MIN, 2700, KELVIN_NEUTRAL):
            for brightness in (0.15, 0.5, 1.0):
                _, green, _ = build_ramp(kelvin, brightness, red=True)
                self.assertEqual(set(green), {0}, f"green survived at {kelvin}K")

    def test_blue_is_zero_too(self):
        # Red is strictly the more extreme of the two modes. If it ever left
        # blue behind it would be a weaker setting than the switch above it.
        _, _, blue = build_ramp(KELVIN_NEUTRAL, 1.0, red=True)
        self.assertEqual(set(blue), {0}, "red mode left blue on")

    def test_red_channel_is_untouched(self):
        # The point of red mode is removing the other two, not dimming this
        # one. If red came down as well it would just be a dark screen.
        plain = build_ramp(KELVIN_MIN, 1.0)
        reddened = build_ramp(KELVIN_MIN, 1.0, red=True)
        self.assertEqual(plain[0], reddened[0])

    def test_it_is_actually_different_from_the_warmest_amber(self):
        # The reason this mode exists. A real blackbody never stops emitting
        # green, so the slider bottoms out at roughly a third green — and
        # that leftover green is what reads as amber rather than red. If this
        # ever stopped being true, red mode would be a duplicate switch.
        _, amber_green, _ = build_ramp(KELVIN_MIN, 1.0)
        _, red_green, _ = build_ramp(KELVIN_MIN, 1.0, red=True)
        self.assertGreater(
            amber_green[self.TOP] / 65535, 0.25, "the warmest amber lost its green"
        )
        self.assertEqual(red_green[self.TOP], 0)

    def test_red_supersedes_zero_blue(self):
        # They aren't independent: red is zero_blue plus green. Asking for
        # both must mean the same thing as asking for red.
        self.assertEqual(
            build_ramp(KELVIN_NEUTRAL, 1.0, zero_blue=True, red=True),
            build_ramp(KELVIN_NEUTRAL, 1.0, red=True),
        )

    def test_temperature_is_pinned_regardless_of_what_was_asked_for(self):
        pinned = build_ramp(KELVIN_MIN, 1.0, red=True)
        for kelvin in (KELVIN_MIN, 2700, 4000, KELVIN_NEUTRAL, 99999):
            self.assertEqual(
                build_ramp(kelvin, 1.0, red=True), pinned, f"{kelvin}K leaked in"
            )

    def test_paper_mode_cannot_put_green_back(self):
        # Paper lifts the floor of every channel before the multipliers, so a
        # zero green multiplier still wins. Same interaction that protects
        # the zero-blue promise, checked directly rather than reasoned about.
        _, green, blue = build_ramp(KELVIN_NEUTRAL, 1.0, red=True, paper=True)
        self.assertEqual(set(green), {0}, "paper leaked green past red mode")
        self.assertEqual(set(blue), {0}, "paper leaked blue past red mode")

    def test_green_and_blue_are_zeroed_defensively_not_by_the_curve(self):
        # At KELVIN_MIN the blackbody curve already returns zero blue, and
        # red mode pins to KELVIN_MIN — so deleting the explicit zeros leaves
        # every other assertion here passing. The guards exist so the promise
        # survives a change to the curve, the pinning, or the rounding, which
        # means the only way to test them is to feed in a curve that does
        # return green and blue, and require zeros anyway.
        leaky = lambda kelvin: (1.0, 1.0, 1.0)  # noqa: E731
        with mock.patch("gamma.kelvin_to_rgb", side_effect=leaky):
            _, green, blue = build_ramp(KELVIN_MIN, 1.0, red=True)
        self.assertEqual(set(green), {0}, "green survived a curve that returned green")
        self.assertEqual(set(blue), {0}, "blue survived a curve that returned blue")

    def test_that_leaky_curve_would_otherwise_show_up(self):
        # Keeps the test above from going vacuous: the same patched curve has
        # to produce green and blue when red mode is off.
        leaky = lambda kelvin: (1.0, 1.0, 1.0)  # noqa: E731
        with mock.patch("gamma.kelvin_to_rgb", side_effect=leaky):
            _, green, blue = build_ramp(KELVIN_MIN, 1.0, red=False)
        self.assertNotEqual(set(green), {0})
        self.assertNotEqual(set(blue), {0})

    def test_the_swatch_is_pure_red_even_off_the_slider(self):
        # build_ramp clamps its temperature before use, so pinning is belt and
        # braces there. kelvin_to_hex does not clamp — without the pin, a
        # temperature past the top of the scale would dim the red channel and
        # the preview swatch would quietly stop being red.
        for kelvin in (KELVIN_MIN, 2700, KELVIN_NEUTRAL, 99999):
            self.assertEqual(
                kelvin_to_hex(kelvin, 1.0, red=True), "#ff0000", f"at {kelvin}K"
            )

    def test_still_monotonic_and_in_range(self):
        for brightness in (0.15, 0.5, 1.0):
            for name, channel in zip(
                "rgb", build_ramp(KELVIN_NEUTRAL, brightness, red=True)
            ):
                self.assertGreaterEqual(min(channel), 0, f"{name} negative")
                self.assertLessEqual(max(channel), 65535, f"{name} over 16 bits")
                for i in range(1, RAMP_SIZE):
                    self.assertGreaterEqual(
                        channel[i], channel[i - 1], f"{name} dips at {i}"
                    )

    def test_brightness_still_dims_it(self):
        full, half = build_ramp(KELVIN_MIN, 1.0, red=True), build_ramp(
            KELVIN_MIN, 0.5, red=True
        )
        self.assertAlmostEqual(
            half[0][self.TOP] / full[0][self.TOP], 0.5, places=3
        )

    def test_the_swatch_says_pure_red(self):
        self.assertEqual(kelvin_to_hex(KELVIN_NEUTRAL, 1.0, red=True), "#ff0000")
        # And agrees with the ramp it previews, like every other swatch.
        channels = build_ramp(KELVIN_NEUTRAL, 1.0, red=True)
        for index, name in enumerate("rgb"):
            swatch = int(
                kelvin_to_hex(KELVIN_NEUTRAL, 1.0, red=True)[
                    1 + index * 2 : 3 + index * 2
                ],
                16,
            )
            from_ramp = round(channels[index][self.TOP] / 65535 * 255)
            self.assertLessEqual(abs(swatch - from_ramp), 1, f"{name} disagrees")


class TestReset(unittest.TestCase):
    """What "give the screen back" actually asks for.

    reset() is the path taken when the app is switched off, when it quits,
    and when it's killed — so getting it wrong leaves someone's screen tinted
    with no app running to explain why. The OS call underneath needs a real
    display, but which ramp reset() *asks* for doesn't, so that part is
    tested here by intercepting apply().
    """

    def test_reset_asks_for_a_completely_untouched_screen(self):
        controller = GammaController()
        with mock.patch.object(
            GammaController, "apply", return_value=True
        ) as applied:
            controller.reset()
        applied.assert_called_once()
        kwargs = applied.call_args.kwargs
        self.assertEqual(kwargs["kelvin"], KELVIN_NEUTRAL)
        self.assertEqual(kwargs["brightness"], 1.0)
        # Spelled out rather than left to the defaults, so that a mode added
        # later can't quietly make reset mean "reset most of it".
        self.assertIs(kwargs["zero_blue"], False)
        self.assertIs(kwargs["paper"], False)
        self.assertIs(kwargs["red"], False)

    def test_the_ramp_reset_asks_for_is_the_identity(self):
        # The other half: that those arguments really do mean "untouched".
        red, green, blue = build_ramp(KELVIN_NEUTRAL, 1.0, zero_blue=False, paper=False)
        expected = [i * 257 for i in range(RAMP_SIZE)]
        self.assertEqual([red, green, blue], [expected, expected, expected])


class TestKelvinToHex(unittest.TestCase):
    """The preview swatch — what the user is promised before they let go."""

    def test_neutral_full_brightness_is_pure_white(self):
        self.assertEqual(kelvin_to_hex(KELVIN_NEUTRAL, 1.0), "#ffffff")

    def test_always_a_well_formed_colour(self):
        for kelvin in SLIDER:
            for brightness in (0.15, 0.5, 1.0):
                for zero_blue in (False, True):
                    swatch = kelvin_to_hex(kelvin, brightness, zero_blue)
                    self.assertRegex(
                        swatch, r"^#[0-9a-f]{6}$", f"malformed at {kelvin}K"
                    )

    def test_swatch_agrees_with_the_ramp_it_previews(self):
        # The swatch is a promise about what the screen will do. If it drifts
        # from build_ramp the preview lies, which is worse than no preview.
        for kelvin in (KELVIN_MIN, 2700, 4000, KELVIN_NEUTRAL):
            for zero_blue in (False, True):
                swatch = kelvin_to_hex(kelvin, 1.0, zero_blue)
                channels = build_ramp(kelvin, 1.0, zero_blue)
                top = RAMP_SIZE - 1
                for index, name in enumerate("rgb"):
                    from_swatch = int(swatch[1 + index * 2 : 3 + index * 2], 16)
                    from_ramp = round(channels[index][top] / 65535 * 255)
                    self.assertLessEqual(
                        abs(from_swatch - from_ramp),
                        1,
                        f"{name} swatch disagrees with ramp at {kelvin}K",
                    )

    def test_zero_blue_shows_no_blue(self):
        self.assertEqual(kelvin_to_hex(KELVIN_NEUTRAL, 1.0, zero_blue=True)[5:7], "00")

    def test_brightness_floor_matches_the_ramp(self):
        self.assertEqual(kelvin_to_hex(2700, 0.0), kelvin_to_hex(2700, 0.15))


if __name__ == "__main__":
    unittest.main()
