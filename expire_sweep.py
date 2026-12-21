#!/usr/bin/env python3
"""Marks BUIWORK job posts as EXPIRED by scanning our own public channel pages.

Why: reader.py marks the posts it makes from now on. This sweep also catches posts made earlier, and acts as a
daily safety net. It only touches posts that look like BUIWORK job cards (they have a Source line and a deadline).

Usage:
  python expire_sweep.py --dry-run          # list what would be changed
  python expire_sweep.py                    # do it
  python expire_sweep.py --days 30          # how far back to look (default 21)
Environment: BOT_TOKEN
"""
import argparse
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone

import requests

import config as C
import reader as R


def fetch(handle, before=None):
    url = "https://t.me/s/%s" % handle + ("?before=%d" % before if before else "")
    try:
        r = requests.get(url, headers={"User-Agent": R.UA}, timeout=25)
    except requests.RequestException:
        return None
    return r.text if r.status_code == 200 else None


def all_posts(handle, days, max_pages, fetcher=None, pause=1.5):
    """Every post of a public channel from the last `days` days (newest page first, then older pages)."""
    fetcher = fetcher or fetch
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    seen, before = {}, None
    for _ in range(max_pages):
        page = fetcher(handle, before)
        msgs = R.parse_page(page) if page else []
        if not msgs:
            break
        for m in msgs:
            seen[m["id"]] = m
        oldest = min(msgs, key=lambda m: m["id"])
        if before is not None and oldest["id"] >= before:
            break
        before = oldest["id"]
        if oldest["date"] and oldest["date"] < cutoff:
            break
        time.sleep(pause)
    return sorted(seen.values(), key=lambda m: m["id"])


def field_for_tags(tags):
    """Which field channel a post belongs to, judged from its hashtags (used for Hub posts)."""
    low = [t.lstrip("#").lower() for t in tags]
    if any(t in ("ngo", "un") for t in low):
        return C.CHANNELS["health"]
    for sub, chan, _kws in C.FIELDS:
        if sub.lower() in low:
            return C.CHANNELS[chan]
    return None


def parse_own(text):
    """Read a BUIWORK job card back from its plain text. Returns None if it is not a live job card."""
    lines = [l.strip() for l in text.split("\n") if l.strip()]
    if not lines or "EXPIRED" in lines[0].upper() or not re.search(r"Source:\s*@\w+", text):
        return None
    dl = R.find_deadline(text)
    if not dl:
        return None
    emp = pl = ""
    for l in lines[:8]:
        m = re.search(r"\U0001F3E2\s*(.*?)\s*(?=\U0001F4CD|$)", l)          # older layout: employer and place on one line
        if m and not emp:
            emp = m.group(1).strip()
        m = re.search(r"\U0001F4CD\s*(?:Location:\s*)?(.+)$", l)
        if m and not pl:
            pl = re.sub(r"\s*\((?:on-?site|hybrid|remote)\)\s*$", "", m.group(1).strip(), flags=re.I)
    if not emp and len(lines) > 2 and "|" in lines[1] and not re.match(r"^[\U0001F000-\U0001FFFF\u2600-\u27BF]", lines[2]) \
            and not R.is_hashtag_line(lines[2]):
        emp = lines[2]                                                          # current layout: employer is the third line
    tags = next((l for l in lines[:16] if R.is_hashtag_line(l)), "")
    posted = re.search(r"Posted:?\s+(\d{1,2} [A-Za-z]{3} \d{4})", text)
    src = re.search(r"Source:\s*@(\w+)", text)
    return {"dl": dl, "ti": R.EMOJI.sub("", lines[0]).strip(), "em": emp, "pl": pl, "tg": tags,
            "pd": posted.group(1) if posted else "", "sc": src.group(1) if src else ""}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--days", type=int, default=21)
    ap.add_argument("--max-pages", type=int, default=80)
    ap.add_argument("--max-edits", type=int, default=150)
    ap.add_argument("--chat", help="only this channel, e.g. @buiwork_tech")
    args = ap.parse_args()
    dry = args.dry_run or os.environ.get("DRY_RUN", "").lower() == "true"
    token = os.environ.get("BOT_TOKEN", "")
    targets = list(C.CHANNELS.values()) + ([C.HUB_CHAT] if getattr(C, "HUB_CHAT", "") else [])
    if args.chat:
        targets = [args.chat]
    if not dry:
        if not token:
            sys.exit("BOT_TOKEN is not set (use --dry-run to look without changing anything).")
        if not R.preflight(token, targets):
            sys.exit("Stopping: fix the problem(s) marked !! above, then run again. Nothing was changed.")
    today = datetime.now(timezone.utc).astimezone(R.EAT).date()
    edits = scanned = 0
    for chat in targets:
        posts = all_posts(chat.lstrip("@"), args.days, args.max_pages)
        print("- %s: read %d posts from the last %d days" % (chat, len(posts), args.days))
        scanned += len(posts)
        for p in posts:
            info = parse_own(p["text"])
            if not info or info["dl"] >= today:
                continue
            if edits >= args.max_edits:
                print("  reached %d edits, the rest waits for the next sweep" % args.max_edits)
                break
            e = dict(info, c=chat, m=p["id"], k="photo" if p["photo"] else "text",
                     f=field_for_tags(info["tg"].split()) if chat == getattr(C, "HUB_CHAT", "") else chat)
            if dry:
                print("  would mark EXPIRED: #%d %s (deadline %s)" % (p["id"], info["ti"][:50], info["dl"]))
                edits += 1
                continue
            ok, msg = R.expire_edit(token, e, info["dl"])
            print("  %s #%d %s [%s]" % ("EXPIRED" if ok else "! failed", p["id"], info["ti"][:50], msg))
            edits += 1 if ok else 0
            time.sleep(C.SECONDS_BETWEEN_EDITS)
    print("\n== Sweep summary ==\n  posts read: %d\n  posts marked EXPIRED%s: %d" % (
        scanned, " (dry run, nothing changed)" if dry else "", edits))


if __name__ == "__main__":
    main()
