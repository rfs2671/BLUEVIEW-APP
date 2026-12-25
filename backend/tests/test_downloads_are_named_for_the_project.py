"""Every plan download says what it is: "<Project> - Takeoff - <day>.xlsx", with safe characters and no ids."""
import sys
from pathlib import Path
from urllib.parse import unquote

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lib import plan_words as W  # noqa: E402


def test_names_and_headers():
    assert W.download_name("588 Boyland", "Takeoff", "2026-12-23", "xlsx") == "588 Boyland - Takeoff - 2026-12-23.xlsx"
    assert W.download_name(' A/B: "C"? <D>|*\\ ', "Takeoff", "2026-12-23", "pdf") == "A B C D - Takeoff - 2026-12-23.pdf"
    assert W.download_name("..", "Takeoff", "2026-12-23", "pdf").startswith("Project - ")
    assert len(W.download_name("x" * 300, "Problems to check", "2026-12-23", "xlsx")) <= 100
    h = W.attachment("Ñandú Hall", "Problems to check", "2026-12-23", "xlsx")
    h.encode("latin-1")                                                    # a header the server can send
    assert unquote(h.split("filename*=UTF-8''")[1]) == "Ñandú Hall - Problems to check - 2026-12-23.xlsx"
    assert 'attachment; filename="' in h
