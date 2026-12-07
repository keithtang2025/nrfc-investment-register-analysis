import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from check_new_report import load_known, parse_quarters  # noqa: E402


def test_parses_link_text_and_encoded_urls():
    html = (
        '<a href="/files/NRFC%20Investment%20Report%203rd%20quarter%202026.pdf">'
        "NRFC Investment Report 3rd quarter 2026.pdf</a>"
        "<li>4th quarter 2025</li><li>NRFC Investment Report 1st Quarter 2024</li>"
    )
    assert parse_quarters(html) == {"2026 Q3", "2025 Q4", "2024 Q1"}


def test_ignores_unrelated_text():
    assert parse_quarters("<p>Annual Report 2024-25, quarter of a billion</p>") == set()


def test_known_list_covers_register_to_sep_2026():
    known = load_known()
    assert "2026 Q3" in known and len(known) == 13
