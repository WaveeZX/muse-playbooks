#!/usr/bin/env python3
"""
update-thanks-card.py - Auto-update the "From the last letter" card on the
Muse Playbooks thanks page (prompts/thanks/index.html) from the Monday letter.

WHEN IT RUNS
  Right after the Monday letter sends, as part of the Monday ~10:36 AM flow
  (letter send -> thanks card update -> search-index update). Run it from a
  checkout or any directory; it fetches the CURRENT thanks page from GitHub
  itself, so a stale local copy can never be edited by accident.

USAGE
  python3 scripts/update-thanks-card.py <letter.html> --date 2026-12-14 \
      --summary "One-line summary for the card."
  python3 scripts/update-thanks-card.py <letter.html> --date 2026-12-14 \
      --out prompts/thanks/index.html

  --date YYYY-MM-DD   The Monday the letter went out. Defaults to the most
                      recent Monday. Must be a Monday; anything else fails.
  --summary TEXT      One-line summary for the card. REQUIRED unless the
                      letter file carries a <!-- thanks-card-summary: ... -->
                      marker (see below). An explicit --summary wins over
                      the marker.
  --archive-url URL   Override the built archive URL. Only use the real URL
                      copied from the Buttondown archive, and only when the
                      built URL fails verification: Buttondown sometimes
                      truncates a long slug (Week 2's "Apply to the right
                      jobs every day without touching a form" became
                      .../apply-to-the-right-jobs-every-day-without-touching/).
                      The override is still verified live and must return 200.
  --thanks-url URL    Where to fetch the current thanks page from. Defaults
                      to the raw GitHub URL for main. Use --thanks-path to
                      work from a local copy instead (testing only).
  --thanks-path FILE  Local copy of prompts/thanks/index.html to edit.
  --out FILE          Where to write the updated page. Defaults to
                      prompts/thanks/index.html in the current directory.
                      The script NEVER writes back to the live file on its
                      own; push the result with `github push-files`.

WHAT IT DOES
  1. Reads the subject from the letter's <title> (the letter's subject line).
  2. Builds the Buttondown archive URL from the subject: lowercase, drop %,
     strip punctuation, spaces to hyphens. Verifies the URL live with an
     HTTP request and FAILS if it does not return 200.
  3. Replaces ONLY four fields inside the "From the last letter" card
     (the <div class="card"> block holding id="thanks-letter"): the date,
     the title, the summary, and the "Read this issue" archive link.
     Nothing else in the file is touched: not the base64 starter PDF on
     line 68, not the pageIndex search entry on line ~92 (owned by the
     search-index automation), not the footer, not the scripts.
  4. Verifies by diff that the only changed lines are the card's four
     fields, then prints the diff and the verified archive URL.

THE SUMMARY RULE (read this before you skip --summary)
  The summary is editorial input, not something the script invents. The live
  Week 3 summary is a hand-written paraphrase and does NOT appear verbatim
  in the Week 3 letter (the letter's dek is "Adobe rejected 87 percent of
  my first big batch. The fix was not better images. It is 3 checks I run
  before I upload anything..."). No deterministic rule reproduces it: the
  first sentence of the dek, the first paragraph, and the diagram text all
  give different strings. So the script refuses to guess. It takes the
  summary from --summary, or from an optional marker in the letter file:

      <!-- thanks-card-summary: Adobe rejected 87 percent of my AI photos. Three checks fixed it: spacing, similarity, and a 100 percent zoom inspection. -->

  Put the marker in the letter file at send time and the script picks it up
  with no extra argument. If neither --summary nor the marker is present,
  the script exits non-zero and prints exactly that. No summary is ever
  silently invented.

  Week 3 test: running this script against the Week 3 letter file with
  --date 2026-12-07 and --summary set to the live summary produces EXACTLY
  the card that is live now (zero diff). That is the regression test.

PUBLIC COPY RULES
  No em dashes anywhere in the card copy (the script fails on one). Muse AI
  only in public copy; the letter and the card must never name another AI.
"""

import argparse
import difflib
import html
import http.client
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import date, timedelta
from pathlib import Path

REPO = "WaveeZX/muse-playbooks"
BRANCH = "main"
THANKS_PATH = "prompts/thanks/index.html"
DEFAULT_THANKS_URL = (
    f"https://raw.githubusercontent.com/{REPO}/{BRANCH}/{THANKS_PATH}"
)
ARCHIVE_BASE = "https://buttondown.com/museplaybooks/archive"
CARD_ANCHOR = 'id="thanks-letter"'
EM_DASH = "\u2014"


def fail(message):
    print(f"ERROR: {message}", file=sys.stderr)
    sys.exit(1)


def most_recent_monday(today=None):
    today = today or date.today()
    return today - timedelta(days=today.weekday())


def parse_args(argv):
    parser = argparse.ArgumentParser(
        description="Update the thanks page 'From the last letter' card."
    )
    parser.add_argument("letter", type=Path, help="Letter HTML file")
    parser.add_argument(
        "--date",
        default=None,
        help="Letter Monday date, YYYY-MM-DD (default: most recent Monday)",
    )
    parser.add_argument(
        "--summary",
        default=None,
        help="One-line card summary (overrides the thanks-card-summary marker)",
    )
    parser.add_argument(
        "--archive-url",
        default=None,
        help="Override the archive URL built from the subject (still verified live)",
    )
    parser.add_argument(
        "--thanks-url",
        default=DEFAULT_THANKS_URL,
        help="URL to fetch the current thanks page from",
    )
    parser.add_argument(
        "--thanks-path",
        type=Path,
        default=None,
        help="Local copy of the thanks page to edit (testing only)",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=Path(THANKS_PATH),
        help="Where to write the updated page (default: prompts/thanks/index.html)",
    )
    return parser.parse_args(argv)


def extract_subject(letter_text):
    match = re.search(r"<title>(.*?)</title>", letter_text, re.S | re.I)
    if not match:
        fail("letter file has no <title>; cannot determine the subject")
    subject = html.unescape(match.group(1)).strip()
    if not subject:
        fail("letter <title> is empty")
    return subject


def extract_marker_summary(letter_text):
    match = re.search(
        r"<!--\s*thanks-card-summary:\s*(.*?)\s*-->", letter_text, re.S
    )
    if not match:
        return None
    summary = html.unescape(match.group(1)).strip()
    return summary or None


def build_slug(subject):
    slug = subject.lower()
    slug = slug.replace("%", "")
    slug = re.sub(r"[^a-z0-9\s-]", "", slug)
    slug = re.sub(r"[\s-]+", "-", slug)
    slug = slug.strip("-")
    if not slug:
        fail(f"subject {subject!r} produces an empty archive slug")
    return slug


def verify_archive_url(url):
    last_error = None
    for attempt in (1, 2):
        request = urllib.request.Request(
            url,
            method="GET",
            headers={"User-Agent": "MusePlaybooks-thanks-card/1.0"},
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                if response.status != 200:
                    fail(f"archive URL {url} returned HTTP {response.status}, not 200")
                return url
        except urllib.error.HTTPError as exc:
            fail(f"archive URL {url} returned HTTP {exc.code}, not 200")
        except (urllib.error.URLError, http.client.HTTPException, OSError) as exc:
            last_error = exc
            if attempt == 1:
                time.sleep(2)
    fail(f"could not reach archive URL {url}: {last_error}")


def format_card_date(letter_date):
    return letter_date.strftime("%B %-d, %Y")


def replace_card(page_text, card_date, subject, summary, archive_url):
    """Replace only the four card fields. Returns (new_text, changed_lines)."""
    anchor_at = page_text.find(CARD_ANCHOR)
    if anchor_at == -1:
        fail(f"card anchor {CARD_ANCHOR!r} not found in the thanks page")
    card_open = page_text.rfind('<div class="card">', 0, anchor_at)
    if card_open == -1:
        fail("could not find the opening <div class=\"card\"> before the anchor")
    card_close = page_text.find("</div>", anchor_at)
    if card_close == -1:
        fail("could not find the closing </div> of the card")
    card_close += len("</div>")
    card = page_text[card_open:card_close]

    esc_subject = html.escape(subject, quote=True)
    esc_summary = html.escape(summary, quote=True)
    if EM_DASH in subject or EM_DASH in summary:
        fail("card copy must not contain an em dash")

    replacements = [
        (
            r'(<p class="small">)([^<]*)(</p>)',
            r"\g<1>" + html.escape(card_date, quote=True) + r"\g<3>",
            "date",
        ),
        (
            r'(<p><strong>)(.*?)(</strong></p>)',
            r"\g<1>" + esc_subject + r"\g<3>",
            "title",
        ),
        (
            r'(</strong></p>\n<p>)(.*?)(</p>)',
            r"\g<1>" + esc_summary + r"\g<3>",
            "summary",
        ),
        (
            r'(<a class="btn" href=")(https://buttondown\.com/museplaybooks/archive/[^"]*)(")',
            r"\g<1>" + archive_url + r"\g<3>",
            "archive link",
        ),
    ]

    new_card = card
    for pattern, replacement, field in replacements:
        matches = re.findall(pattern, new_card, flags=re.S)
        if len(matches) != 1:
            fail(
                f"expected exactly 1 {field} field inside the card, "
                f"found {len(matches)}; refusing to edit"
            )
        new_card = re.sub(pattern, replacement, new_card, count=1, flags=re.S)

    if new_card == card:
        return page_text, []

    new_text = page_text[:card_open] + new_card + page_text[card_close:]
    old_lines = page_text.splitlines(keepends=True)
    new_lines = new_text.splitlines(keepends=True)
    changed = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(
        a=old_lines, b=new_lines, autojunk=False
    ).get_opcodes():
        if tag != "equal":
            changed.extend(range(i1 + 1, i2 + 1))
    return new_text, changed


def main(argv=None):
    args = parse_args(argv)

    try:
        letter_date = (
            date.fromisoformat(args.date)
            if args.date
            else most_recent_monday()
        )
    except ValueError:
        fail(f"--date {args.date!r} is not a valid YYYY-MM-DD date")
    if letter_date.weekday() != 0:
        fail(
            f"--date {letter_date.isoformat()} is a "
            f"{letter_date.strftime('%A')}, not a Monday; "
            "the letter Monday date is required"
        )

    if not args.letter.is_file():
        fail(f"letter file not found: {args.letter}")
    letter_text = args.letter.read_text(encoding="utf-8")
    subject = extract_subject(letter_text)

    summary = args.summary
    summary_source = "--summary"
    if summary is None:
        summary = extract_marker_summary(letter_text)
        summary_source = "thanks-card-summary marker"
    if summary is None:
        fail(
            "no summary supplied: pass --summary \"...\" or add a "
            "<!-- thanks-card-summary: ... --> marker to the letter file. "
            "The summary is editorial input; it is never invented."
        )
    summary = summary.strip()
    if not summary:
        fail("summary is empty")

    slug = build_slug(subject)
    archive_url = args.archive_url or f"{ARCHIVE_BASE}/{slug}/"
    if args.archive_url:
        print(f"Note: using --archive-url override (built URL was {ARCHIVE_BASE}/{slug}/)")
    verify_archive_url(archive_url)

    if args.thanks_path is not None:
        if not args.thanks_path.is_file():
            fail(f"thanks page not found: {args.thanks_path}")
        page_text = args.thanks_path.read_text(encoding="utf-8")
        thanks_source = str(args.thanks_path)
    else:
        request = urllib.request.Request(
            args.thanks_url,
            headers={"User-Agent": "MusePlaybooks-thanks-card/1.0"},
        )
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                if response.status != 200:
                    fail(
                        f"fetching the thanks page returned HTTP {response.status}"
                    )
                page_text = response.read().decode("utf-8")
        except urllib.error.URLError as exc:
            fail(f"could not fetch the thanks page: {exc.reason}")
        thanks_source = args.thanks_url

    card_date = format_card_date(letter_date)
    new_text, changed_lines = replace_card(
        page_text, card_date, subject, summary, archive_url
    )

    # Safety: the only lines that may change are the card's four fields.
    # The card is a 7-line block; changed lines must sit inside it.
    anchor_line = next(
        (i + 1 for i, line in enumerate(page_text.splitlines()) if CARD_ANCHOR in line),
        None,
    )
    if anchor_line is None:
        fail("card anchor line not found (checked twice, giving up)")
    card_lines = set(range(anchor_line - 1, anchor_line + 6))
    outside = [n for n in changed_lines if n not in card_lines]
    if outside:
        fail(
            f"refusing to write: changes would fall outside the card "
            f"(lines {outside}); the card spans lines "
            f"{min(card_lines)}-{max(card_lines)}"
        )

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(new_text, encoding="utf-8")

    print(f"Letter:   {args.letter}")
    print(f"Subject:  {subject}")
    print(f"Date:     {card_date} ({letter_date.isoformat()})")
    print(f"Summary:  {summary}  [from {summary_source}]")
    print(f"Archive:  {archive_url}  [verified HTTP 200]")
    print(f"Source:   {thanks_source}")
    print(f"Wrote:    {args.out}")
    if not changed_lines:
        print("Changed:  nothing - the card already matches this letter (no-op).")
    else:
        print(f"Changed lines in {THANKS_PATH}: {changed_lines}")
        diff = difflib.unified_diff(
            page_text.splitlines(),
            new_text.splitlines(),
            fromfile=f"a/{THANKS_PATH}",
            tofile=f"b/{THANKS_PATH}",
            lineterm="",
        )
        print("\n".join(diff))
    return 0


if __name__ == "__main__":
    sys.exit(main())
