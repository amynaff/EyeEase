"""test_row_note.py — the muted line under an option switch.

Small, but the failure is silent in the way this project keeps getting
caught by: the line would simply show the wrong text, or go blank and stay
blank, and nothing would crash or log. The original bug it came from was
visible only because two labels collided on screen.

Skipped rather than failed when customtkinter isn't installed, so that
`python3 -m unittest discover` still runs the color and schedule tests on a
system Python with no dependencies.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    from app_ui import _RowNote
except ImportError:  # customtkinter missing — see module docstring
    _RowNote = None


class FakeLabel:
    """Stands in for the CTkLabel, recording what it was last told to show."""

    def __init__(self):
        self.text = None

    def configure(self, text):
        self.text = text


@unittest.skipIf(_RowNote is None, "customtkinter not installed")
class TestRowNote(unittest.TestCase):
    def test_it_starts_on_the_description(self):
        # A row that never sets a status still has to read correctly on
        # launch, which is the case that doesn't announce itself: every
        # switch looks fine until you notice the explanation never appeared.
        label = FakeLabel()
        _RowNote(label, "Softens black to gray")
        self.assertEqual(label.text, "Softens black to gray")

    def test_a_row_with_no_description_starts_empty(self):
        label = FakeLabel()
        _RowNote(label, None)
        self.assertEqual(label.text, "")

    def test_a_status_takes_the_line(self):
        label = FakeLabel()
        note = _RowNote(label, "Blue channel off entirely")
        note.configure(text="no blue, backlight steady")
        self.assertEqual(label.text, "no blue, backlight steady")

    def test_clearing_brings_the_description_back(self):
        # The one that would fail silently: every switch clears its note by
        # passing an empty string when it's turned off. If that blanked the
        # line instead of restoring it, the row would lose its explanation
        # permanently after a single toggle.
        label = FakeLabel()
        note = _RowNote(label, "Blue channel off entirely")
        note.configure(text="no blue, backlight steady")
        note.configure(text="")
        self.assertEqual(label.text, "Blue channel off entirely")

    def test_clearing_with_no_argument_also_restores(self):
        label = FakeLabel()
        note = _RowNote(label, "Green off too")
        note.configure(text="no blue, no green")
        note.configure()
        self.assertEqual(label.text, "Green off too")

    def test_a_row_with_no_description_just_goes_blank(self):
        # "Launch at login" has no description. Clearing its status should
        # leave an empty line, not the string "None".
        label = FakeLabel()
        note = _RowNote(label, None)
        note.configure(text="takes effect next login")
        note.configure(text="")
        self.assertEqual(label.text, "")

    def test_the_status_can_change_without_losing_the_description(self):
        label = FakeLabel()
        note = _RowNote(label, "Blue channel off entirely")
        note.configure(text="no blue, backlight steady")
        note.configure(text="no blue — can't hold this backlight")
        self.assertEqual(label.text, "no blue — can't hold this backlight")
        note.configure(text="")
        self.assertEqual(label.text, "Blue channel off entirely")


if __name__ == "__main__":
    unittest.main()
