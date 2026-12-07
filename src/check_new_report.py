"""Check NRFC's reporting page for quarterly investment reports not yet in the register.

Run weekly by .github/workflows/check-new-report.yml. Compares the quarters listed on
NRFC's reporting page with data/reference/known_quarterly_reports.txt and prints any new
ones. With --github-output, it also writes the result for the workflow to open an issue.

Exit codes: 0 = checked (new reports or not), 1 = page could not be read or parsed.
"""

import argparse
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

REPORTING_URL = "https://www.nrf.gov.au/who-we-are/our-governance/reporting"
ROOT = Path(__file__).resolve().parents[1]
KNOWN_FILE = ROOT / "data" / "reference" / "known_quarterly_reports.txt"

# Matches "3rd quarter 2026", "3rd%20quarter%202026" (decoded first) and similar.
QUARTER_RE = re.compile(r"\b([1-4])(?:st|nd|rd|th)\s+quarter\s+(20\d{2})\b", re.IGNORECASE)


def parse_quarters(html: str) -> set[str]:
    """Return quarters mentioned on the page, as 'YYYY Qn' strings."""
    text = urllib.parse.unquote(html)
    return {f"{year} Q{q}" for q, year in QUARTER_RE.findall(text)}


def load_known(path: Path = KNOWN_FILE) -> set[str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return {ln.strip() for ln in lines if ln.strip() and not ln.startswith("#")}


def fetch(url: str, attempts: int = 3) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "nrfc-investment-register-check/1.0"})
    for i in range(attempts):
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.read().decode("utf-8", errors="replace")
        except Exception as exc:  # network errors, HTTP errors
            if i == attempts - 1:
                raise
            print(f"Fetch failed ({exc}); retrying", file=sys.stderr)
            time.sleep(10 * (i + 1))
    raise RuntimeError("unreachable")


def sort_key(q: str) -> tuple[int, int]:
    year, qn = q.split(" Q")
    return int(year), int(qn)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--github-output", action="store_true", help="write results for GitHub Actions")
    args = ap.parse_args()

    try:
        html = fetch(REPORTING_URL)
    except Exception as exc:
        print(f"ERROR: could not read {REPORTING_URL}: {exc}")
        return 1

    on_page = parse_quarters(html)
    if not on_page:
        print("ERROR: no quarterly reports found on the page. The page layout may have changed.")
        return 1

    new = sorted(on_page - load_known(), key=sort_key)
    print(f"Quarters on NRFC page: {len(on_page)}. Latest: {max(on_page, key=sort_key)}")
    print("New reports: " + (", ".join(new) if new else "none"))

    if args.github_output and "GITHUB_OUTPUT" in os.environ:
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as fh:
            fh.write(f"new={','.join(new)}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
