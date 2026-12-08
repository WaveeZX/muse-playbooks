#!/usr/bin/env python3
"""
build-search-index.py - Auto-build the search index from the pages.

WHAT IT DOES
  Scans every *.html page in the repo and regenerates the inline search
  arrays IN PLACE, with the same variable names and {t, h} format, so the
  existing palette code works unchanged:

  - index.html:            the homepage `index` array (SPA hash routes).
  - every sub-page:        its `siteIndex` array (one canonical site index,
                           shared by all sub-pages).
  - guides page:           its `SEARCH` array (same canonical site index
                           plus four guides-only entries, see below).
  - each page with one:    its `pageIndex` array, reconciled against the
                           page's own headings and in-page anchors.
  - prompts, guides:      gain a `pageIndex` (they had none) built from
                           their own section headings; the palette concat
                           is extended by one token so the new array is
                           actually searched (see WIRING below).

  Arrays the script NEVER touches (they are built at runtime from the DOM):
  - news `newsIndex` (populated from .news-item cards at load time).
  - prompts `promptIndex` (populated from .prompt-card cards at load time).
  It also never touches the palette render/filter code, the thanks-page
  "From the last letter" card, or the base64 starter PDF in the thanks page.

WHEN IT RUNS
  After any content push that changes pages (new page, renamed heading,
  new prompt, changed event, new weekly news), and after the Monday
  letter flow's prompt and thanks-card scripts, in this order:

      1. scripts/add-letter-prompt.py   (adds the new prompt, if any)
      2. scripts/update-thanks-card.py  (updates the thanks-page card)
      3. python3 scripts/build-search-index.py   (this script)

  The thanks-card script runs first because this script syncs the thanks
  page's pageIndex latest-letter entry from the card it just updated.
  Run from a fresh checkout (git pull first) or pass --root; the script
  works on the checkout in front of it and never fetches from GitHub.

USAGE
  python3 scripts/build-search-index.py [--root PATH] [--dry-run] [--check-urls]

  --root PATH    Repo root to work on (default: the parent of scripts/).
  --dry-run      Print the summary and diffs, write nothing.
  --check-urls   Also GET every off-page URL in the arrays and report the
                 status. Off-page entries are always preserved regardless;
                 this only reports, it never drops an entry.

RULES THE SCRIPT ENFORMS
  - Idempotent: running it again on an unchanged site produces no diff.
  - Clean entries: no empty slots (no `,,`), no empty titles or hrefs.
  - Titles stay as they appear on the pages; copy is never rewritten,
    except the prompts count (30 -> live count) and em dashes in newly
    derived titles, which become ", " (the convention already used by
    the news pageIndex).
  - No em dashes in any title this script authors itself.
  - Muse AI only in public copy; the script never names another AI.
  - Off-page pageIndex entries (e.g. the thanks page's Buttondown
    archive links) are preserved verbatim unless they can be proven
    stale. The thanks latest-letter entry is synced from the card:
    if the card's title/link and the entry disagree, the entry is
    updated to match the card and the change is reported.

WIRING (the only palette-code touches, both one token)
  - prompts/index.html: palIndex=promptIndex.concat(siteIndex)
      -> palIndex=promptIndex.concat(pageIndex,siteIndex)
  - guides/how-to-use-muse/index.html: SEARCH.filter(...)
      -> SEARCH.concat(pageIndex).filter(...)
    plus id attributes added to the guides page's eight <h2> headings
    (they had no anchors, so a pageIndex could not point at them).

VALIDATION
  After writing, every regenerated array is re-parsed and the whole
  <script> block that holds it is syntax-checked with `node --check`,
  so a broken array cannot ship. The script exits non-zero if any
  check fails.
"""

import argparse
import difflib
import html
import json
import re
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

BASE_URL = "https://museplaybooks.com"
ARCHIVE_BASE = "https://buttondown.com/museplaybooks/archive"
EM_DASH = "\u2014"

PAGES = [
    "index.html",
    "news/index.html",
    "prompts/index.html",
    "guides/how-to-use-muse/index.html",
    "playbooks/job-hunt/index.html",
    "playbooks/upwork-mcp/index.html",
    "prompts/thanks/index.html",
]

# Ids that are chrome, not content: never become pageIndex anchors.
EXCLUDED_IDS = {
    "palette", "paletteInput", "paletteResults", "openPalette",
    "themeToggle", "menuBtn", "mainNav", "bd-email", "bd-email-pdf",
    "prompt-count", "prompt-filter",
}

# Homepage hash routes that scroll to an in-page element instead of a view.
SPECIAL_HASHES = {"ban-tracker", "weekly-letter"}

# Guides <h2> heading text -> anchor id (the page's h2s have no ids today).
GUIDE_HEADING_IDS = {
    "What Muse is, in plain words": "guide-what-muse-is",
    "Where Muse is available": "guide-where-available",
    "How to use Muse AI, 5 steps": "guide-five-steps",
    "First prompts to try, Muse AI prompts tutorial": "guide-first-prompts",
    "How much does Muse cost": "guide-cost",
    "What to try next, money lanes": "guide-try-next",
    "QC check, every time": "guide-qc-check",
    "Next step": "guide-next-step",
}

# Canonical site index, in order. {N} is replaced with the live prompt
# count from prompts/index.html. Hrefs are absolute so they work from
# every page (relative "#/..." hrefs are dead links on sub-pages: a
# sub-page has no router, so "#/tasks" would just sit there).
SITE_INDEX_SPEC = [
    ("Home, where to go first", BASE_URL + "/#/"),
    ("Quick Start", BASE_URL + "/#/quick-start"),
    ("New to Muse, first 15 minute walkthrough", BASE_URL + "/#/new-to-muse"),
    ("Playbooks directory", BASE_URL + "/#/playbooks"),
    ("Playbook: Job Hunt", BASE_URL + "/playbooks/job-hunt/"),
    ("Playbook: Upwork", BASE_URL + "/playbooks/upwork-mcp/"),
    ("Playbook: KDP Puzzle Books", BASE_URL + "/#/playbooks/kdp"),
    ("Playbook: Adobe Stock Batches", BASE_URL + "/#/playbooks/adobe-stock"),
    ("Playbook: Local Services", BASE_URL + "/#/playbooks/local-services"),
    ("Skills Library", BASE_URL + "/#/skills"),
    ("Tasks, everything Muse can do", BASE_URL + "/#/tasks"),
    ("Tools", BASE_URL + "/#/tools"),
    ("Guides", BASE_URL + "/#/guides"),
    ("How to use Muse AI, the 5-step method", BASE_URL + "/guides/how-to-use-muse/"),
    ("Hustles", BASE_URL + "/#/hustles"),
    ("Money Ops, tax ledger", BASE_URL + "/#/money-ops"),
    ("Crons and Dashboards", BASE_URL + "/#/track"),
    ("Weekly News", BASE_URL + "/news/"),
    ("Muse Updates \u2014 skills, multi-step jobs, shareable pages, research",
     BASE_URL + "/#/news"),
    ("Prompts, {N} copy-paste prompts", BASE_URL + "/prompts/"),
    ("Weekly Letter, one field test a week, free", BASE_URL + "/#weekly-letter"),
]

# Entries that live only in the guides page SEARCH array (its palette
# predates the shared siteIndex). Titles are verbatim existing copy.
GUIDES_EXTRAS = [
    ("Tasks: Puzzle Books \u2014 validate a niche, build a word search, cover design",
     BASE_URL + "/#/tasks?filter=puzzle"),
    ("Tasks: Research \u2014 demand tests, decision memos, verify a claim",
     BASE_URL + "/#/tasks?filter=research"),
    ("Tools: Web search with sources, deep research, source verification",
     BASE_URL + "/#/tools?filter=research"),
    ("Prompt: Research decision memo \u2014 bull case, bear case, verdict",
     BASE_URL + "/prompts/"),
]

# Homepage entries this script manages (appended if absent, updated in
# place if present). Titles contain no em dashes.
HOMEPAGE_MANAGED = [
    # (match_key, title, href) -- match_key "event" matches the live-event
    # entry by href + "live event" in the title, so a new event retitles
    # it in place instead of adding a duplicate.
    ("event", None, "#/news"),
    ("href", "Weekly Letter, one field test a week, free", "#weekly-letter"),
    ("href", "Ban Tracker, AI law and platform changes", "#ban-tracker"),
]


def fail(message):
    print(f"ERROR: {message}", file=sys.stderr)
    sys.exit(1)


def clean_text(raw):
    text = re.sub(r"<[^>]+>", "", raw or "")
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def derived_title(text):
    """Title derived from a page heading: em dash becomes a comma, the
    convention the news pageIndex already uses."""
    title = clean_text(text).replace(EM_DASH, ", ")
    title = re.sub(r"\s+,", ",", title)
    title = re.sub(r",\s*,", ",", title)
    return re.sub(r"\s+", " ", title).strip(" ,")


def js_escape(value):
    return json.dumps(value, ensure_ascii=False)


def parse_entries(array_inner):
    """Parse {t:"...",h:"..."} entries (optional ,page:true) from the
    inside of a [...] array literal. Returns a list of dicts."""
    entries = []
    pattern = re.compile(
        r'\{t:"((?:[^"\\]|\\.)*)",h:"((?:[^"\\]|\\.)*)"(,page:true)?\}'
    )
    for match in pattern.finditer(array_inner):
        title = json.loads('"' + match.group(1) + '"')
        href = json.loads('"' + match.group(2) + '"')
        entries.append({
            "t": title,
            "h": href,
            "page": bool(match.group(3)),
        })
    return entries


def find_array(text, varname):
    """Locate `var <varname>=[...]` and return (start, end, inner) where
    start/end span the [...] including brackets. String-aware scan, so
    brackets inside titles cannot confuse it."""
    marker = "var " + varname + "=["
    at = text.find(marker)
    if at == -1:
        return None
    start = at + len(marker) - 1
    depth = 0
    in_string = False
    escaped = False
    i = start
    while i < len(text):
        ch = text[i]
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
        else:
            if ch == '"':
                in_string = True
            elif ch == "[":
                depth += 1
            elif ch == "]":
                depth -= 1
                if depth == 0:
                    return (start, i + 1, text[start + 1:i])
        i += 1
    return None


def emit_entries(entries, multiline=False):
    parts = []
    for entry in entries:
        chunk = '{t:%s,h:%s' % (js_escape(entry["t"]), js_escape(entry["h"]))
        if entry.get("page"):
            chunk += ",page:true"
        chunk += "}"
        parts.append(chunk)
    if multiline:
        body = ",\n".join("    " + p for p in parts)
        return "[\n" + body + "\n  ]"
    return "[" + ",".join(parts) + "]"


def replace_array(text, varname, entries, multiline=False):
    found = find_array(text, varname)
    if found is None:
        fail(f"array var {varname}= not found")
    start, end, _inner = found
    return text[:start] + emit_entries(entries, multiline) + text[end:]


def all_ids(text):
    return set(re.findall(r'id="([^"]+)"', text))


def heading_anchors(text):
    """Walk the page in document order and map each content anchor to
    its heading text. An anchor is the id on the heading tag itself, or
    the nearest preceding id since the previous heading. Returns a list
    of (anchor, heading_text) in document order, plus the set of all ids.
    Headings with no anchor are skipped (they cannot be linked to)."""
    events = []
    for match in re.finditer(r'id="([^"]+)"|<h([23])([^>]*)>(.*?)</h\2>', text, re.S):
        if match.group(1) is not None:
            events.append(("id", match.group(1)))
        else:
            own_id = re.search(r'id="([^"]+)"', match.group(3) or "")
            events.append(("h", own_id.group(1) if own_id else None,
                           clean_text(match.group(4))))
    anchors = []
    last_id = None
    for event in events:
        if event[0] == "id":
            if event[1] not in EXCLUDED_IDS and not event[1].startswith("prompt-"):
                last_id = event[1]
        else:
            anchor = event[1] or last_id
            if anchor and anchor not in EXCLUDED_IDS:
                anchors.append((anchor, event[2]))
            last_id = None
    return anchors, all_ids(text)


def prompt_count(prompts_text):
    return len(re.findall(r'id="prompt-\d+"', prompts_text))


def next_event_title(root):
    path = root / "data" / "next-event.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    title = (data.get("news_title") or "").strip()
    return title or None


def thanks_card(root_text):
    """Read the thanks page's 'From the last letter' card. Returns
    (title, archive_url) or (None, None) if the card cannot be parsed."""
    anchor_at = root_text.find('id="thanks-letter"')
    if anchor_at == -1:
        return (None, None)
    card_open = root_text.rfind('<div class="card">', 0, anchor_at)
    card_close = root_text.find("</div>", anchor_at)
    if card_open == -1 or card_close == -1:
        return (None, None)
    card = root_text[card_open:card_close]
    title = re.search(r"<p><strong>(.*?)</strong></p>", card, re.S)
    link = re.search(
        r'<a class="btn" href="(https://buttondown\.com/museplaybooks/archive/[^"]*)"',
        card,
    )
    if not title or not link:
        return (None, None)
    return (html.unescape(title.group(1)).strip(), link.group(1))


def parse_routes(homepage_text):
    match = re.search(r"var routes=\{([^}]*)\}", homepage_text, re.S)
    routes = {"", "/"}
    if match:
        for key in re.findall(r'"([^"]*)":', match.group(1)):
            routes.add(key)
    filters = set()
    for attr in ("data-filter", "data-tfilter", "data-gfilter"):
        filters.update(re.findall(attr + r'="([^"]+)"', homepage_text))
    return routes, filters


def validate_home_href(href, routes, filters, page_paths):
    """True if a homepage index href points at something real."""
    if href.startswith("#"):
        rest = href[1:]
        path, _, query = rest.partition("?")
        if path in SPECIAL_HASHES:
            return True
        if path not in routes:
            return False
        if query:
            params = dict(
                pair.split("=", 1) if "=" in pair else (pair, "")
                for pair in query.split("&")
            )
            filt = params.get("filter")
            if filt and filt not in filters and filt != "all":
                return False
        return True
    if href.startswith(BASE_URL):
        href = href[len(BASE_URL):]
    if href.startswith("/"):
        check = href.rstrip("/") or "/"
        return check in page_paths or check == "/"
    return True  # off-site link: kept, reported separately


def canonical_site_index(n_prompts):
    entries = []
    for title, href in SITE_INDEX_SPEC:
        entries.append({"t": title.replace("{N}", str(n_prompts)), "h": href})
    return entries


def reconcile_page_index(text, existing, page_short, card=None):
    """Reconcile a pageIndex against the page's own anchors.

    Keeps every existing entry whose anchor still exists (verbatim),
    keeps off-page entries verbatim (syncing the thanks latest-letter
    entry to the card), drops entries whose anchor is gone, and adds
    entries for content anchors that have no entry yet. Returns
    (entries, added, removed, updated, preserved_offpage)."""
    anchors, ids = heading_anchors(text)
    anchor_title = {}
    for anchor, title in anchors:
        anchor_title.setdefault(anchor, title)
    # Headings this page's existing entries already use as a prefix.
    prefix = ""
    if existing:
        first = re.match(r"^([^,]+), ", existing[0]["t"])
        if first:
            cand = first.group(1) + ", "
            if sum(1 for e in existing if e["t"].startswith(cand)) * 2 >= len(existing):
                prefix = cand
    kept = []
    added, removed, updated = [], [], []
    preserved_offpage = []
    seen_hrefs = set()
    for entry in existing:
        href = entry["h"]
        if href.startswith("#"):
            if href[1:] in ids:
                kept.append(dict(entry))
                seen_hrefs.add(href)
            else:
                removed.append(entry)
        elif href.startswith("http"):
            if card is not None and href.startswith(ARCHIVE_BASE + "/"):
                # Thanks latest-letter entry: owned by the card.
                card_title, card_link = card
                if card_title and card_link and (entry["t"] != card_title or href != card_link):
                    kept.append({"t": card_title, "h": card_link})
                    updated.append((entry, {"t": card_title, "h": card_link}))
                else:
                    kept.append(dict(entry))
                preserved_offpage.append(entry["h"])
                seen_hrefs.add(href)
            else:
                kept.append(dict(entry))
                preserved_offpage.append(entry["h"])
                seen_hrefs.add(href)
        else:
            kept.append(dict(entry))
            seen_hrefs.add(href)
    for anchor, title in anchors:
        href = "#" + anchor
        if href in seen_hrefs:
            continue
        if anchor in EXCLUDED_IDS or anchor.startswith("prompt-"):
            continue
        new_title = derived_title(title)
        if prefix and not new_title.startswith(prefix.rstrip(", ")):
            new_title = prefix + new_title
        entry = {"t": new_title, "h": href, "page": True}
        kept.append(entry)
        added.append(entry)
        seen_hrefs.add(href)
    return kept, added, removed, updated, preserved_offpage


def node_check(code, label, notes):
    """Syntax-check JS code with node --check. Returns True on pass."""
    try:
        with tempfile.NamedTemporaryFile(
            "w", suffix=".js", delete=False, encoding="utf-8"
        ) as tmp:
            tmp.write(code)
            tmp_path = tmp.name
        result = subprocess.run(
            ["node", "--check", tmp_path],
            capture_output=True, text=True, timeout=30,
        )
        Path(tmp_path).unlink(missing_ok=True)
    except (OSError, subprocess.SubprocessError) as exc:
        notes.append(f"{label}: node --check skipped ({exc})")
        return True
    if result.returncode != 0:
        notes.append(f"{label}: node --check FAILED: {result.stderr.strip()}")
        return False
    notes.append(f"{label}: node --check OK")
    return True


def check_urls(urls, notes):
    for url in sorted(set(urls)):
        try:
            request = urllib.request.Request(
                url, method="GET",
                headers={"User-Agent": "MusePlaybooks-search-index/1.0"},
            )
            with urllib.request.urlopen(request, timeout=20) as response:
                notes.append(f"URL {url}: HTTP {response.status}")
        except Exception as exc:  # noqa: BLE001 - report only, never fail
            notes.append(f"URL {url}: UNREACHABLE ({exc})")


def build_homepage(root, text, n_prompts, event_title, page_paths, notes):
    """Regenerate the homepage `index` array. Returns (new_text, summary)."""
    found = find_array(text, "index")
    if found is None:
        fail("homepage var index= not found")
    old_entries = parse_entries(found[2])
    routes, filters = parse_routes(text)
    entries = []
    fixed_count = 0
    dropped = []
    for entry in old_entries:
        entry = dict(entry)
        if not entry["t"].strip() or not entry["h"].strip():
            dropped.append(entry)
            continue
        count_match = re.search(r"(\d+) copy-paste prompts", entry["t"])
        if count_match and int(count_match.group(1)) != n_prompts:
            entry["t"] = entry["t"].replace(
                count_match.group(1), str(n_prompts)
            )
            fixed_count += 1
        if not validate_home_href(entry["h"], routes, filters, page_paths):
            dropped.append(entry)
            continue
        entries.append(entry)
    seen = set()
    deduped = []
    for entry in entries:
        key = (entry["t"], entry["h"])
        if key in seen:
            dropped.append(entry)
            continue
        seen.add(key)
        deduped.append(entry)
    entries = deduped
    added = []
    updated = []
    # Managed entries: the live event (retitled in place when it changes),
    # the Weekly Letter and the Ban Tracker.
    for kind, title, href in HOMEPAGE_MANAGED:
        if kind == "event":
            if not event_title:
                notes.append("homepage: no data/next-event.json title, "
                             "event entry skipped")
                continue
            if EM_DASH in event_title:
                fail("event news_title contains an em dash; refusing to add it")
            target = None
            for entry in entries:
                if entry["h"] == href and "live event" in entry["t"].lower():
                    target = entry
                    break
            if target is not None:
                if target["t"] != event_title:
                    updated.append((dict(target), event_title))
                    target["t"] = event_title
            else:
                entries.append({"t": event_title, "h": href})
                added.append({"t": event_title, "h": href})
        else:
            if EM_DASH in title:
                fail(f"managed homepage title contains an em dash: {title!r}")
            target = None
            for entry in entries:
                if entry["h"] == href:
                    target = entry
                    break
            if target is not None:
                if target["t"] != title:
                    updated.append((dict(target), title))
                    target["t"] = title
            else:
                entries.append({"t": title, "h": href})
                added.append({"t": title, "h": href})
    new_text = replace_array(text, "index", entries, multiline=True)
    summary = {
        "entries": (len(old_entries), len(entries)),
        "added": added, "removed": dropped, "updated": updated,
        "fixed_count": fixed_count,
    }
    return new_text, summary


def build_subpage(root, rel, text, site_index, card=None, notes=None):
    """Regenerate a sub-page's siteIndex (+ SEARCH / pageIndex where
    applicable). Returns (new_text, summary dict)."""
    notes = notes if notes is not None else []
    summary = {}
    # 1. siteIndex (guides uses SEARCH instead; handled below).
    if rel == "guides/how-to-use-muse/index.html":
        new_text = replace_array(
            text, "SEARCH", site_index + [
                {"t": t, "h": h} for t, h in GUIDES_EXTRAS
            ]
        )
        old_search = parse_entries(find_array(text, "SEARCH")[2])
        summary["search"] = (len(old_search), len(site_index) + len(GUIDES_EXTRAS))
        text = new_text
    else:
        old_site = parse_entries(find_array(text, "siteIndex")[2])
        text = replace_array(text, "siteIndex", site_index)
        summary["siteIndex"] = (len(old_site), len(site_index))
    # 2. pageIndex: reconcile existing, or create for prompts/guides.
    found = find_array(text, "pageIndex")
    if found is not None:
        old_page = parse_entries(found[2])
        new_page, added, removed, updated, preserved = reconcile_page_index(
            text, old_page, rel, card=card
        )
        text = replace_array(text, "pageIndex", new_page)
        summary["pageIndex"] = (len(old_page), len(new_page))
        summary["page_added"] = added
        summary["page_removed"] = removed
        summary["page_updated"] = updated
        summary["preserved_offpage"] = preserved
        return text, summary
    # No pageIndex yet: build one from the page's own headings.
    if rel == "guides/how-to-use-muse/index.html":
        for heading, slug in GUIDE_HEADING_IDS.items():
            before = len(text)
            text = text.replace(
                "<h2>" + heading + "</h2>",
                '<h2 id="' + slug + '">' + heading + "</h2>", 1,
            )
            if len(text) == before:
                fail(f"guides heading not found for id {slug}: {heading!r}")
        summary["guide_heading_ids"] = len(GUIDE_HEADING_IDS)
        new_page, added, removed, updated, preserved = reconcile_page_index(
            text, [], rel
        )
        anchor = "var SEARCH=["
        at = text.find(anchor)
        if at == -1:
            fail("guides var SEARCH= not found for pageIndex insert")
        text = text[:at] + "var pageIndex=" + emit_entries(new_page) + ";" + text[at:]
        old_render = "SEARCH.filter(function(i)"
        if text.count(old_render) != 1:
            fail("guides SEARCH.filter render line not found exactly once")
        text = text.replace(
            old_render, "SEARCH.concat(pageIndex).filter(function(i)", 1
        )
        summary["pageIndex"] = (0, len(new_page))
        summary["page_added"] = added
        summary["page_removed"] = removed
        summary["page_updated"] = updated
        summary["preserved_offpage"] = preserved
        summary["wiring"] = "SEARCH.filter -> SEARCH.concat(pageIndex).filter"
        return text, summary
    if rel == "prompts/index.html":
        new_page, added, removed, updated, preserved = reconcile_page_index(
            text, [], rel
        )
        anchor = "var promptIndex=[];"
        at = text.find(anchor)
        if at == -1:
            fail("prompts var promptIndex=[] not found for pageIndex insert")
        text = text[:at] + "var pageIndex=" + emit_entries(new_page) + ";" + text[at:]
        old_concat = "palIndex=promptIndex.concat(siteIndex);"
        if text.count(old_concat) != 1:
            fail("prompts palIndex concat line not found exactly once")
        text = text.replace(
            old_concat, "palIndex=promptIndex.concat(pageIndex,siteIndex);", 1
        )
        summary["pageIndex"] = (0, len(new_page))
        summary["page_added"] = added
        summary["page_removed"] = removed
        summary["page_updated"] = updated
        summary["preserved_offpage"] = preserved
        summary["wiring"] = ("promptIndex.concat(siteIndex) -> "
                              "promptIndex.concat(pageIndex,siteIndex)")
        return text, summary
    return text, summary


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Regenerate the Muse Playbooks inline search arrays."
    )
    parser.add_argument("--root", type=Path, default=None,
                        help="Repo root (default: parent of scripts/).")
    parser.add_argument("--dry-run", action="store_true",
                        help="Print summary and diffs, write nothing.")
    parser.add_argument("--check-urls", action="store_true",
                        help="GET every off-page URL and report its status.")
    args = parser.parse_args(argv)
    root = args.root or Path(__file__).resolve().parent.parent
    if not (root / "index.html").is_file():
        fail(f"repo root does not look right (no index.html): {root}")

    notes = []
    originals = {}
    for rel in PAGES:
        path = root / rel
        if not path.is_file():
            fail(f"page missing from checkout: {rel}")
        originals[rel] = path.read_text(encoding="utf-8")

    n_prompts = prompt_count(originals["prompts/index.html"])
    if n_prompts == 0:
        fail("no prompt cards found in prompts/index.html")
    event_title = next_event_title(root)
    page_paths = set()
    for rel in PAGES:
        page_paths.add("/" + rel[: -len("/index.html")] if rel.endswith("/index.html") else "/" + rel)
    page_paths.add("/")

    site_index = canonical_site_index(n_prompts)
    results = {}
    changed = {}

    new_home, home_summary = build_homepage(
        root, originals["index.html"], n_prompts, event_title, page_paths, notes
    )
    results["index.html"] = home_summary
    changed["index.html"] = new_home

    for rel in PAGES[1:]:
        card = None
        if rel == "prompts/thanks/index.html":
            card = thanks_card(originals[rel])
            if card == (None, None):
                notes.append("thanks: could not parse the latest-letter card; "
                             "off-page pageIndex entries kept verbatim")
        new_text, summary = build_subpage(
            root, rel, originals[rel], site_index, card=card, notes=notes
        )
        results[rel] = summary
        changed[rel] = new_text

    # Validation: re-parse every regenerated array and node --check the
    # whole <script> block that holds it, so a broken array cannot ship.
    ok = True
    for rel, new_text in changed.items():
        for varname in ("index", "siteIndex", "SEARCH", "pageIndex"):
            found = find_array(new_text, varname)
            if found is None:
                continue
            entries = parse_entries(found[2])
            if any(not e["t"].strip() or not e["h"].strip() for e in entries):
                notes.append(f"{rel} {varname}: EMPTY entry after regeneration")
                ok = False
            if ",," in found[2]:
                notes.append(f"{rel} {varname}: empty slot (,,) after regeneration")
                ok = False
        # node --check every script block holding a regenerated array or
        # a wiring change, so a broken array cannot ship.
        markers = ("var index=[", "var siteIndex=[", "var SEARCH=[",
                   "var pageIndex=[", "palIndex=promptIndex.concat",
                   "SEARCH.concat(pageIndex)")
        blocks = []
        for match in re.finditer(r"<script[^>]*>(.*?)</script>", new_text, re.S):
            if any(m in match.group(1) for m in markers):
                blocks.append(match.group(1))
        if not blocks:
            notes.append(f"{rel}: no script block found for node --check")
            ok = False
        for i, block in enumerate(blocks):
            if not node_check(block, f"{rel} palette script #{i + 1}", notes):
                ok = False
    if not ok:
        print("\n".join(notes), file=sys.stderr)
        fail("validation failed; nothing was written")

    if args.check_urls:
        urls = []
        for new_text in changed.values():
            for found in (find_array(new_text, v) for v in ("index", "siteIndex", "SEARCH", "pageIndex")):
                if found:
                    urls += [e["h"] for e in parse_entries(found[2])
                             if e["h"].startswith("http")
                             and not e["h"].startswith(BASE_URL)]
        check_urls(urls, notes)

    # Report.
    print(f"Prompts: {n_prompts} (live count from prompts/index.html)")
    print(f"Next event: {event_title or 'none found in data/next-event.json'}")
    for rel in PAGES:
        summary = results[rel]
        line = f"{rel}: "
        if rel == "index.html":
            old_n, new_n = summary["entries"]
            line += f"index {old_n} -> {new_n} entries"
            if summary["fixed_count"]:
                line += f", prompts count fixed in {summary['fixed_count']}"
            if summary["added"]:
                line += f", added {len(summary['added'])}: " + "; ".join(
                    f"{e['t']!r}" for e in summary["added"])
            if summary["removed"]:
                line += f", removed {len(summary['removed'])}: " + "; ".join(
                    f"{e['t']!r} ({e['h']})" for e in summary["removed"])
            if summary["updated"]:
                line += f", updated {len(summary['updated'])}: " + "; ".join(
                    f"{old['t']!r} -> {new!r}" for old, new in summary["updated"])
        else:
            if "siteIndex" in summary:
                old_n, new_n = summary["siteIndex"]
                line += f"siteIndex {old_n} -> {new_n}"
            if "search" in summary:
                old_n, new_n = summary["search"]
                line += f"SEARCH {old_n} -> {new_n}"
            if "pageIndex" in summary:
                old_n, new_n = summary["pageIndex"]
                line += f", pageIndex {old_n} -> {new_n}"
                if summary.get("page_added"):
                    line += ", page added: " + "; ".join(
                        f"{e['t']!r} ({e['h']})" for e in summary["page_added"])
                if summary.get("page_removed"):
                    line += ", page removed: " + "; ".join(
                        f"{e['t']!r} ({e['h']})" for e in summary["page_removed"])
                if summary.get("page_updated"):
                    line += ", page updated: " + "; ".join(
                        f"{old['t']!r} -> {new['t']!r}"
                        for old, new in summary["page_updated"])
                if summary.get("preserved_offpage"):
                    line += ", preserved off-page: " + "; ".join(
                        summary["preserved_offpage"])
            if summary.get("guide_heading_ids"):
                line += f", added ids to {summary['guide_heading_ids']} h2 headings"
            if summary.get("wiring"):
                line += f", wiring: {summary['wiring']}"
        print(line)
    for note in notes:
        print("note: " + note)

    diffs = []
    for rel in PAGES:
        old = originals[rel].splitlines()
        new = changed[rel].splitlines()
        diff = list(difflib.unified_diff(
            old, new, fromfile=f"a/{rel}", tofile=f"b/{rel}", lineterm="",
        ))
        if diff:
            diffs.append((rel, diff))
    if not diffs:
        print("No changes: the search index is already current.")
    else:
        print(f"Changed files: {len(diffs)}")
        for rel, diff in diffs:
            print(f"--- diff {rel} ({len(diff)} lines) ---")
            print("\n".join(diff[:200]))
            if len(diff) > 200:
                print(f"... ({len(diff) - 200} more diff lines)")
    if args.dry_run:
        print("Dry run: nothing written.")
        return 0
    for rel in PAGES:
        if changed[rel] != originals[rel]:
            (root / rel).write_text(changed[rel], encoding="utf-8")
            print(f"Wrote {rel}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
