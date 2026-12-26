"""One colour means one thing over all the pictures of a list: red the structural plan, orange the architect's, yellow what could not be read. Orange used to
be the structural plan's concrete in the pictures of pipes and the architect's in the pictures of plans that differ."""
import os
import sys

import pytest
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from lib import plan_clash_concrete as X  # noqa: E402
from lib import plan_clash_more as M  # noqa: E402


def sq(x, y, w, h):
    return [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]


REF = {"page_id": "a", "sheet_number": "A-1"}


def crops():
    """The picture of a pipe in a wall, of a wall two plans draw in two places, of an area nobody could read, and of a member under another drawing."""
    pipe = {"page_id": "a", "sheet": "A-1", "box": [0, 0, 300, 300], "member": sq(20, 20, 200, 20), "tint": [sq(20, 100, 200, 20)], "marks": [[60, 30, 3]], "runs": [], "hits": []}
    plans = X._crop_of_picture({"a_sheet": REF, "box": [0, 0, 300, 300], "polygons": {"structural_a": [sq(20, 20, 200, 20)], "architect_a": [sq(20, 100, 200, 20)]}})
    lift = M.picture("a", "A-1", 150, 150, half=(150, 150), member=sq(20, 100, 200, 20))
    return {"pipe": pipe, "plans": plans, "unread": dict(pipe, member=[], tint_of="unread"), "lift": lift}


def colour_at(crop, x, y):
    img = X.draw_crop(Image.new("RGB", (300, 300), "white"), crop, 72.0)
    return img.getpixel((x, y))


@pytest.mark.parametrize("which, want", [("pipe", "red"), ("plans", "orange"), ("unread", "yellow"), ("lift", "red")])
def test_a_fill_has_the_colour_of_the_plan_that_draws_it(which, want):
    r, g, b = colour_at(crops()[which], 150, 110)
    got = "red" if abs(g - b) < 12 and r > g + 20 else "orange" if r - g > 20 and g - b > 40 else "yellow" if abs(r - g) < 25 and g - b > 60 else (r, g, b)
    assert got == want


def test_the_words_under_a_picture_name_the_same_colours():
    c = crops()
    k = X.picture_key({"kind": "vertical_in_concrete_wall", "title": "A pipe drawn inside a concrete wall", "crop": c["pipe"]})
    assert "Red outline" in k and "Light red: concrete of the structural plan" in k and "range" not in k
    assert "Orange: concrete of the architect's plan" in X.picture_key({"kind": "structure_vs_architect", "title": "Concrete wall", "crop": c["plans"]})
    k = X.picture_key({"what": "Shaded area", "crop": c["unread"]})
    assert "Yellow: the area the app could not read" in k and "range" not in k


def test_no_check_says_the_structural_plan_is_orange():
    lib = os.path.join(os.path.dirname(__file__), "..", "lib")
    for f in os.listdir(lib):
        if f.startswith("plan_clash") and f.endswith(".py"):
            text = open(os.path.join(lib, f), encoding="utf-8").read()
            assert "structural plan in orange" not in text and "Orange: concrete of the structural plan" not in text, f
