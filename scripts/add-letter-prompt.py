#!/usr/bin/env python3
"""
add-letter-prompt.py -- auto-add the week's new prompt to the prompts page.

WHEN IT RUNS
------------
Right after the Monday letter sends, after the thanks-card script
(prompts/thanks "From the last letter" card update). It takes that week's
sent letter HTML file and adds its "The prompt that works" prompt to
prompts/index.html as the next numbered card in the letter's lane,
updating every count on the page (page total and the lane total).

EXACT COMMAND (from the repo root)
----------------------------------
    python3 scripts/add-letter-prompt.py <path-to-sent-letter.html>

    # Dry run first: shows the proposed addition, changes nothing.
    python3 scripts/add-letter-prompt.py <letter.html> --dry-run

    # Real run (writes prompts/index.html in place):
    python3 scripts/add-letter-prompt.py <letter.html>

Options:
    --prompts-file PATH   Prompts page to update (default:
                          <repo-root>/prompts/index.html).
    --dry-run             Print the proposed addition, change nothing.

WHAT IT DOES
------------
1. Extracts the prompt from the letter's "The prompt that works" section
   (the monospace block): <br><br> becomes blank lines, entities unescaped.
2. Picks the lane from the letter's "This week is X" line. Mapping:
   Adobe Stock -> adobe-stock, Job hunt -> job-hunt, Upwork -> upwork,
   Tech Help -> tech-help, KDP -> kdp, Tax -> tax, Dashboards -> dashboards.
   An unmapped or ambiguous lane prints the proposal and STOPS.
3. Dedup: normalizes (lowercase, collapse whitespace) the new prompt and
   compares it against every prompt-text-N on the page, full text and
   first 120 characters. A match prints the colliding prompt and STOPS.
4. Derives a short title from the prompt's first clause and a one-line
   Outcome from the letter. Title: first sentence, bracketed placeholders
   stripped; a multi-paragraph workflow prompt gets ", start to finish"
   appended so it does not collide with a sibling's title. Outcome: only
   the known multi-paragraph image-batch shape is auto-derived
   ("A complete N image batch, planned and checked using this week's
   letter, ready to upload."). Anything else prints the proposal and
   STOPS instead of guessing.
5. Appends the new card as the next prompt number at the end of the lane
   section, reusing the lane siblings' "See the free method" link, and
   updates every count on the page consistently (page total in title,
   meta description, og/twitter titles, JSON-LD headline, H1, stat,
   "All N" pill, "Showing N of N", filter JS, search index, and the
   spelled-out "Thirty" intro; lane total in tile, pill, lane heading,
   and "Copy all N in this lane" button).
6. Verifies after the edit (card count, no duplicated ids, no stale
   counts left) and prints exactly what it added, or why it stopped.

RULES
-----
- No em dashes in any user-facing copy the script writes.
- Public copy is Muse AI only.
- The script never guesses a lane, a title, or an outcome: when it cannot
  derive one cleanly it prints the proposal and stops (exit 2).
"""

import argparse
import html
import re
import sys
from pathlib import Path

LANE_MAP = [
    ("Adobe Stock", "adobe-stock"),
    ("Job hunt", "job-hunt"),
    ("Upwork", "upwork"),
    ("Tech Help", "tech-help"),
    ("KDP", "kdp"),
    ("Tax", "tax"),
    ("Dashboards", "dashboards"),
]

ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven",
        "eight", "nine", "ten", "eleven", "twelve", "thirteen",
        "fourteen", "fifteen", "sixteen", "seventeen", "eighteen",
        "nineteen"]
TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty",
        "seventy", "eighty", "ninety"]


def num_word(n):
    """Spelled-out number for the page intro ("Thirty prompts, ...")."""
    if n < 20:
        return ONES[n]
    return TENS[n // 10] + ("-" + ONES[n % 10] if n % 10 else "")


def normalize(text):
    return re.sub(r"\s+", " ", html.unescape(text).lower()).strip()


def extract_prompt(letter_html):
    """Pull the prompt text out of the letter's "The prompt that works" box."""
    marker = "The prompt that works"
    pos = letter_html.find(marker)
    if pos == -1:
        raise ValueError('letter has no "The prompt that works" section')
    m = re.search(r"font-family:monospace[^>]*>(.*?)</div>",
                  letter_html[pos:], re.DOTALL)
    if not m:
        raise ValueError('no monospace prompt block found after "The prompt that works"')
    raw = m.group(1)
    raw = re.sub(r"<br\s*/?>\s*<br\s*/?>", "\n\n", raw)
    raw = re.sub(r"<br\s*/?>", "\n", raw)
    raw = re.sub(r"<[^>]+>", "", raw)
    text = html.unescape(raw)
    text = "\n".join(line.rstrip() for line in text.split("\n"))
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if not text:
        raise ValueError("prompt block extracted empty")
    return text


def extract_lane(letter_html):
    """Pick the lane from the letter's "This week is X" line."""
    plain = re.sub(r"<[^>]+>", " ", letter_html)
    plain = html.unescape(re.sub(r"\s+", " ", plain))
    m = re.search(r"This week is ([A-Za-z][A-Za-z &/-]*?)\.", plain)
    if not m:
        return None, None
    lane_text = m.group(1).strip()
    hits = [(name, slug) for name, slug in LANE_MAP
            if lane_text.startswith(name)]
    if len(hits) != 1:
        return lane_text, None
    return lane_text, hits[0][1]


def derive_title(prompt, lane_titles):
    """Short title from the prompt's first clause."""
    first = re.split(r"\.\s", prompt, maxsplit=1)[0].strip()
    # Drop bracketed placeholders and any preposition left dangling by them
    # ("...batch of 20 images for [your stock site]" -> "...batch of 20 images").
    first = re.sub(r"\s+(for|on|with|to|from|in|of|at|by)\s*\[[^\]]*\]",
                   "", first)
    first = re.sub(r"\[[^\]]*\]", "", first).strip()
    first = first.rstrip(".").strip()
    if not first:
        return None
    first = first[0].upper() + first[1:]
    paragraphs = prompt.count("\n\n") + 1
    if paragraphs >= 3:
        first += ", start to finish"
    if len(first) > 70:
        return None
    if normalize(first) in [normalize(t) for t in lane_titles]:
        return None
    return first


def derive_outcome(prompt):
    """One-line Outcome. Only the known multi-paragraph image-batch shape
    is auto-derived; anything else returns None so the run stops."""
    paragraphs = prompt.count("\n\n") + 1
    if paragraphs < 3:
        return None
    m = re.search(r"batch of (\d+) images", prompt, re.IGNORECASE)
    if not m or "image" not in prompt.lower():
        return None
    return ("A complete %s image batch, planned and checked using this "
            "week's letter, ready to upload." % m.group(1))


def escape_prompt(text):
    """HTML-escape prompt text the way the page already does (&#x27; for ')."""
    return (text.replace("&", "&amp;").replace("<", "&lt;")
                .replace(">", "&gt;").replace("'", "&#x27;"))


def replace_or_fail(page, old, new, expected, what):
    found = page.count(old)
    if found != expected:
        raise ValueError("%s: expected %d occurrence(s) of %r, found %d"
                         % (what, expected, old, found))
    return page.replace(old, new)


def main():
    ap = argparse.ArgumentParser(description="Add a letter's prompt to prompts/index.html")
    ap.add_argument("letter", help="sent letter HTML file")
    ap.add_argument("--prompts-file", default=None,
                    help="prompts page to update (default: <repo-root>/prompts/index.html)")
    ap.add_argument("--dry-run", action="store_true",
                    help="print the proposed addition, change nothing")
    args = ap.parse_args()

    script_dir = Path(__file__).resolve().parent
    prompts_path = (Path(args.prompts_file) if args.prompts_file
                    else script_dir.parent / "prompts" / "index.html")
    letter_html = Path(args.letter).read_text(encoding="utf-8")
    page = prompts_path.read_text(encoding="utf-8")

    prompt = extract_prompt(letter_html)
    lane_text, lane = extract_lane(letter_html)

    existing = re.findall(r'<code id="prompt-text-(\d+)">(.*?)</code>',
                          page, re.DOTALL)
    existing_nums = sorted(int(n) for n, _ in existing)
    existing_texts = {int(n): html.unescape(t) for n, t in existing}
    total_old = len(existing)
    new_num = max(existing_nums) + 1 if existing_nums else 1

    # --- lane section, sibling link, lane display name -------------------
    sec_start = page.find('<section class="lane-section" id="%s"' % lane) \
        if lane else -1
    lane_section = ""
    lane_display = ""
    lane_old = 0
    method_href = method_label = None
    if lane and sec_start != -1:
        sec_end = page.find("</section>", sec_start)
        lane_section = page[sec_start:sec_end]
        hm = re.search(r"<h2>([^<]+?) \((\d+) prompts\)</h2>", lane_section)
        if hm:
            lane_display, lane_old = hm.group(1), int(hm.group(2))
        links = re.findall(
            r'<a class="btn btn-ghost" href="([^"]+)">See the free method: ([^<]+?) &rarr;</a>',
            lane_section)
        if links and len(set(links)) == 1:
            method_href, method_label = links[0]
        lane_titles = re.findall(
            r'<h3><span class="prompt-num">\d+</span> ([^<]+)</h3>',
            lane_section)
    else:
        lane_titles = []

    title = derive_title(prompt, lane_titles) if lane else None
    outcome = derive_outcome(prompt)

    def proposal():
        lines = ["PROPOSED ADDITION (not applied):",
                 "  lane text: %s" % lane_text,
                 "  lane slug: %s" % lane,
                 "  title: %s" % title,
                 "  outcome: %s" % outcome,
                 "  prompt (first 300 chars): %s" % prompt[:300].replace("\n", " / "),
                 "  totals: %d -> %d total, %s %d -> %d in lane"
                 % (total_old, total_old + 1, lane, lane_old, lane_old + 1)]
        return "\n".join(lines)

    # --- stops: lane, link, title, outcome -------------------------------
    if not lane:
        print("STOP: lane from %r is unmapped or ambiguous. %s"
              % (lane_text, ""))
        print(proposal())
        return 2
    if sec_start == -1:
        print("STOP: no lane section %r on the prompts page." % lane)
        print(proposal())
        return 2
    if not method_href:
        print("STOP: lane siblings have no single shared "
              "'See the free method' link.")
        print(proposal())
        return 2
    if not title:
        print("STOP: could not derive a clean short title from the "
              "prompt's first clause.")
        print(proposal())
        return 2
    if not outcome:
        print("STOP: could not derive a clean one-line Outcome for this "
              "prompt shape.")
        print(proposal())
        return 2

    # --- dedup ------------------------------------------------------------
    norm_new = normalize(prompt)
    for n, text in sorted(existing_texts.items()):
        norm_old = normalize(text)
        if norm_new == norm_old:
            print("STOP: exact duplicate of prompt-%d. Not adding." % n)
            print("  existing prompt-%d: %s"
                  % (n, text[:200].replace("\n", " / ")))
            return 2
        if norm_new[:120] == norm_old[:120]:
            print("STOP: near-duplicate of prompt-%d (same first 120 "
                  "characters). Not adding." % n)
            print("  existing prompt-%d: %s"
                  % (n, text[:200].replace("\n", " / ")))
            return 2

    if args.dry_run:
        print(proposal())
        print("DRY RUN: nothing changed.")
        return 0

    # --- build the new card ----------------------------------------------
    card = ('<article class="card prompt-card" id="prompt-%d" data-lane="%s">\n'
            '<h3><span class="prompt-num">%d</span> %s</h3>\n'
            '<p><strong>Outcome:</strong> %s</p>\n'
            '<pre><code id="prompt-text-%d">%s</code></pre>\n'
            '<div class="actions prompt-actions"><button type="button" class="btn copy-btn" data-copy="prompt-text-%d">Copy prompt</button> <a class="btn btn-ghost" href="%s">See the free method: %s &rarr;</a></div>\n'
            '</article>'
            % (new_num, lane, new_num, html.escape(title), outcome,
               new_num, escape_prompt(prompt), new_num,
               method_href, html.escape(method_label)))

    last_article = lane_section.rfind("</article>")
    if last_article == -1:
        print("STOP: lane section has no existing card to append after.")
        return 2
    insert_at = sec_start + last_article + len("</article>")
    page = page[:insert_at] + "\n\n" + card + page[insert_at:]

    # --- update counts ----------------------------------------------------
    total_new = total_old + 1
    lane_new = lane_old + 1
    try:
        page = replace_or_fail(page, "%d copy-paste prompts" % total_old,
                               "%d copy-paste prompts" % total_new, 6,
                               "page total 'N copy-paste prompts'")
        page = replace_or_fail(page, "%d copy-paste Muse AI prompts" % total_old,
                               "%d copy-paste Muse AI prompts" % total_new, 1,
                               "meta description")
        page = replace_or_fail(page, '<span class="stat-num">%d</span>' % total_old,
                               '<span class="stat-num">%d</span>' % total_new, 1,
                               "stat number")
        page = replace_or_fail(page, "All %d</button>" % total_old,
                               "All %d</button>" % total_new, 1, "'All N' pill")
        page = replace_or_fail(page, "Showing %d of %d prompts" % (total_old, total_old),
                               "Showing %d of %d prompts" % (total_new, total_new), 1,
                               "'Showing N of N'")
        page = replace_or_fail(page, '"Showing "+shown+" of %d prompts"' % total_old,
                               '"Showing "+shown+" of %d prompts"' % total_new, 1,
                               "filter JS total")
        old_word = num_word(total_old).capitalize()
        new_word = num_word(total_new).capitalize()
        if ("%s prompts, grouped" % old_word) in page:
            page = replace_or_fail(page, "%s prompts, grouped" % old_word,
                                   "%s prompts, grouped" % new_word, 1,
                                   "spelled-out intro")
        else:
            print("NOTE: spelled-out intro %r not found, left as-is."
                  % ("%s prompts, grouped" % old_word))
        tile_pat = re.compile(
            r'(<button type="button" class="lane-tile" data-filter="%s">'
            r'.*?<span class="lane-count">)%d( prompts</span>)'
            % (re.escape(lane), lane_old))
        page, n_sub = tile_pat.subn(r"\g<1>%d\g<2>" % lane_new, page, count=1)
        if n_sub != 1:
            raise ValueError("lane tile: expected 1 substitution, got %d" % n_sub)
        page = replace_or_fail(
            page, 'data-filter="%s">%s (%d)</button>' % (lane, lane_display, lane_old),
            'data-filter="%s">%s (%d)</button>' % (lane, lane_display, lane_new),
            1, "lane pill")
        page = replace_or_fail(page, "<h2>%s (%d prompts)</h2>" % (lane_display, lane_old),
                               "<h2>%s (%d prompts)</h2>" % (lane_display, lane_new),
                               1, "lane heading")
        sec_start2 = page.find('<section class="lane-section" id="%s"' % lane)
        sec_end2 = page.find("</section>", sec_start2)
        section2 = page[sec_start2:sec_end2]
        if section2.count("Copy all %d in this lane" % lane_old) != 1:
            raise ValueError("lane copy button: expected 1 occurrence in lane section")
        section2 = section2.replace("Copy all %d in this lane" % lane_old,
                                    "Copy all %d in this lane" % lane_new)
        page = page[:sec_start2] + section2 + page[sec_end2:]
    except ValueError as e:
        print("STOP: count update failed (%s). Nothing written." % e)
        return 2

    # --- verify -----------------------------------------------------------
    after = re.findall(r'<code id="prompt-text-(\d+)">(.*?)</code>', page, re.DOTALL)
    after_nums = sorted(int(n) for n, _ in after)
    problems = []
    if len(after) != total_new:
        problems.append("card count %d, expected %d" % (len(after), total_new))
    if len(set(after_nums)) != len(after_nums):
        problems.append("duplicated prompt-text ids")
    if len(re.findall(r'id="prompt-\d+"', page)) != total_new:
        problems.append("article id count mismatch")
    if "%d copy-paste prompts" % total_old in page:
        problems.append("stale total '%d copy-paste prompts' remains" % total_old)
    if "of %d prompts" % total_old in page:
        problems.append("stale 'of %d prompts' remains" % total_old)
    if "All %d" % total_old in page:
        problems.append("stale 'All %d' remains" % total_old)
    if normalize(prompt) not in normalize(
            html.unescape(re.search(r'<code id="prompt-text-%d">(.*?)</code>'
                                    % new_num, page, re.DOTALL).group(1))):
        problems.append("new prompt text not found on page")
    if problems:
        print("STOP: verification failed (%s). Nothing written."
              % "; ".join(problems))
        return 2

    prompts_path.write_text(page, encoding="utf-8")
    print("ADDED prompt-%d: %s" % (new_num, title))
    print("  lane: %s (%s)" % (lane_display, lane))
    print("  outcome: %s" % outcome)
    print("  totals: %d -> %d prompts on the page, %s %d -> %d"
          % (total_old, total_new, lane_display, lane_old, lane_new))
    print("  wrote: %s" % prompts_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
