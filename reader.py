#!/usr/bin/env python3
"""BUIWORK reader.

Reads public Telegram job channels through their web preview pages (t.me/s/<handle>),
filters and sorts each job, and reposts it to the right BUIWORK field channel with a
header (title, posted date, place, hashtags), the original message in a collapsible
quote, and a "View original & apply" button that opens the original post.

Usage:
  python reader.py                 # normal run (posts for real)
  python reader.py --dry-run       # print what would be posted, post nothing
  python reader.py --backfill 5    # on the FIRST look at a channel, also take its last 5 posts
  python reader.py --only sera7    # only read one source

Environment variables:
  BOT_TOKEN   bot token from BotFather (required unless --dry-run)
  TEST_CHAT   if set, EVERY post goes to this chat instead (test channel username or numeric id)
  ADMIN_CHAT  optional chat id/username that receives "source went silent" warnings
  BACKFILL    same as --backfill
  DRY_RUN     "true" = same as --dry-run
"""
import argparse
import hashlib
import html
import json
import os
import re
import sys
import time
import unicodedata
from datetime import date, datetime, timedelta, timezone
from difflib import SequenceMatcher

import requests
from bs4 import BeautifulSoup

import config as C

EAT = timezone(timedelta(hours=3))
HERE = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(HERE, "state.json")
UA = "Mozilla/5.0 (compatible; BUIWORK-reader/1.0)"
EMOJI = re.compile("[\U0001F000-\U0001FFFF\u2600-\u27BF\u2B00-\u2BFF\u2300-\u23FF\u25A0-\u25FF\u2190-\u21FF\uFE0F\u200d\u203c\u2049]+")
MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


# --------------------------------------------------------------------------- state
def load_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            s = json.load(f)
    except (OSError, ValueError):
        s = {}
    s.setdefault("last_id", {})
    s.setdefault("posted", [])
    s.setdefault("seen_ok", {})
    s.setdefault("alerted", {})
    s.setdefault("live", [])
    return s


def save_state(state):
    cutoff = (datetime.now(timezone.utc) - timedelta(days=C.MAX_AGE_DAYS + 2)).isoformat()
    state["posted"] = [p for p in state["posted"] if p["t"] >= cutoff][-400:]
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=1)


# --------------------------------------------------------------------------- fetching and parsing
def fetch_page(handle):
    try:
        r = requests.get("https://t.me/s/%s" % handle, headers={"User-Agent": UA}, timeout=25)
    except requests.RequestException as e:
        print("  ! %s: request failed (%s)" % (handle, e.__class__.__name__))
        return None
    if r.status_code != 200:
        print("  ! %s: HTTP %s" % (handle, r.status_code))
        return None
    return r.text


def element_text(el):
    for br in el.find_all("br"):
        br.replace_with("\n")
    txt = unicodedata.normalize("NFKC", el.get_text()).replace("\xa0", " ")
    return "\n".join(line.rstrip() for line in txt.split("\n")).strip()


def parse_iso(s):
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc)
    except (ValueError, AttributeError):
        return None


def parse_page(page):
    soup = BeautifulSoup(page, "html.parser")
    out = []
    for wrap in soup.select("div.tgme_widget_message_wrap"):
        msg = wrap.select_one("div.tgme_widget_message")
        if not msg or not msg.get("data-post"):
            continue
        chan, _, mid = msg["data-post"].partition("/")
        if not mid.isdigit():
            continue
        text_el = msg.select_one("div.tgme_widget_message_text")
        t = msg.select_one("a.tgme_widget_message_date time")
        photo = None
        ph = msg.select_one("a.tgme_widget_message_photo_wrap")
        if ph:
            m = re.search(r"url\(['\"]?([^'\")]+)", ph.get("style", ""))
            if m:
                photo = m.group(1)
        out.append({"chan": chan, "id": int(mid), "text": element_text(text_el) if text_el else "",
                    "date": parse_iso(t.get("datetime")) if t else None, "photo": photo})
    return out


# --------------------------------------------------------------------------- text helpers
PROMO = re.compile("|".join("(?:%s)" % p for p in C.PROMO_PATTERNS), re.I | re.M)
DISPLAY_DROP = re.compile("|".join("(?:%s)" % p for p in C.DISPLAY_ONLY_DROP), re.I)
FOOT = re.compile(C.FOOTER_CUT, re.I)


def clean_body(text, handle, display=True):
    """Remove promotion lines for the source channel and navigation footers."""
    keep = []
    for line in text.split("\n"):
        s_ = line.strip()
        if s_:
            if FOOT.search(s_):
                break
            if PROMO.search(s_) or re.search(r"t\.me/%s\b" % re.escape(handle), s_, re.I):
                continue
            if display and DISPLAY_DROP.search(s_):
                continue
            if re.search(r"@%s\b" % re.escape(handle), s_, re.I) and len(s_) < 120:
                continue
        keep.append(line)
    out = "\n".join(keep).replace("[view details below]", "(see the original post for full details)")
    out = re.sub(r"(?m)^[ \t\u2501\u2500_=\-*\u2022]{3,}$", "", out)
    return re.sub(r"\n{3,}", "\n\n", out).strip()


def hashtags(text):
    """Source hashtags, lowercase, underscores removed (so #health_care == #healthcare)."""
    return [h.lower().replace("_", "") for h in re.findall(r"#([A-Za-z0-9_]+)", text)]


HINTS = {chan: set(h.replace("_", "") for h in hs) for chan, hs in C.HASHTAG_HINTS.items()}


def is_hashtag_line(line):
    toks = line.split()
    return bool(toks) and all(t.startswith("#") for t in toks)


GENERIC_TITLE = re.compile(r"^(job )?(vacancy|vacancies|opportunity|announcement|job (opportunity|vacancy|advert)|"
                           r"we are hiring|hiring|new vacancy|urgent|apply now)\b", re.I)


def _finish_title(t):
    t = re.sub(r"\s+", " ", t).strip()
    if ethiopic_ratio(t) > 0.3:
        m = re.search(r"\(([A-Za-z][^)]{2,80})\)", t)
        if m:
            t = m.group(1).strip()
    if len(t) > 100:
        cut = t[:90]
        cut = cut[:cut.rfind(" ")] if " " in cut else cut
        t = cut.rstrip(" ,.;:-") + "..."
    return t


def extract_title(text):
    raw = [l for l in text.split("\n") if l.strip()]
    lines = [l for l in raw if not is_hashtag_line(l.strip())]
    cleaned = [EMOJI.sub("", l).strip(" -\u2013\u2014\u2022:*") for l in lines]
    cleaned = [l for l in cleaned if l]
    for l in cleaned[:6]:
        m = re.match(r"^(job )?(title|position)\s*[:\-]\s*(.+)$", l, re.I)
        if m and not re.match(r"\d", m.group(3).strip()):
            return _finish_title(m.group(3))
    for l in cleaned[:4]:
        if not GENERIC_TITLE.match(l) and len(l) >= 3:
            return _finish_title(l)
    return "Job opening"


def find_place(text):
    """Return (display, hashtag) for the job location."""
    lines = text.split("\n")
    zone = None
    for l in lines[:30]:
        m = re.match(r"^\W*(work |job )?(locations?|place|duty station|place of work)\s*[:\-]\s*(.+)$", l.strip(), re.I)
        if m:
            zone = re.split(r"\s*\|\s*", m.group(3).strip())[0]
            zone = re.sub(r"\s*\((?:office|head office)\)\s*$", "", zone, flags=re.I).strip()
            break
    hay = [zone] if zone else []
    hay.append("\n".join(lines[:14]))
    hay.append(text)
    for chunk in hay:
        low = chunk.lower()
        for name, tag, aliases in C.CITIES:
            for a in aliases:
                if re.search(r"\b%s\b" % re.escape(a), low):
                    return name, tag
        for town in C.OTHER_TOWNS:
            if re.search(r"\b%s\b" % re.escape(town.lower()), low):
                return town, "Other"
    if zone and len(zone) <= 40:
        return zone, "Other"
    return "Not stated", "Other"


def ethiopic_ratio(text):
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return 0.0
    return sum(1 for c in letters if "\u1200" <= c <= "\u139f" or "\u2d80" <= c <= "\u2ddf") / len(letters)


def parse_date_str(s):
    s = s.strip()
    m = re.search(r"([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})", s)
    if m and m.group(1)[:3].lower() in MONTHS:
        return _mk(int(m.group(3)), MONTHS[m.group(1)[:3].lower()], int(m.group(2)))
    m = re.search(r"(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]{3,9})\.?,?\s+(\d{4})", s)
    if m and m.group(2)[:3].lower() in MONTHS:
        return _mk(int(m.group(3)), MONTHS[m.group(2)[:3].lower()], int(m.group(1)))
    m = re.search(r"([A-Za-z]{3,9}),?\s+(\d{1,2})/(\d{4})", s)
    if m and m.group(1)[:3].lower() in MONTHS:
        return _mk(int(m.group(3)), MONTHS[m.group(1)[:3].lower()], int(m.group(2)))
    m = re.search(r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})", s)
    if m:
        return _mk(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return _mk(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    return None


def _mk(y, mth, d):
    try:
        return datetime(y, mth, d).date()
    except ValueError:
        return None


def deadline_passed(text, today):
    """True only when the post clearly states a deadline that is already past."""
    m = re.search(r"(deadline|closing date|closes?|last date)[^\n:]{0,25}[:\-]\s*([^\n]+)", text, re.I)
    if not m:
        return False
    d = parse_date_str(m.group(2))
    if not d or abs(d.year - today.year) > 1:
        return False
    return d < today


def looks_like_job(text):
    if len(text) < C.MIN_TEXT_LEN:
        return False
    return bool(re.search(r"(deadline|how to apply|apply (now|via|through|by|online|at)|vacanc|job (title|description|"
                          r"opportunity)|requirement|qualification|years? of experience|work experience|we are hiring|"
                          r"is hiring|invites|invitation|send (your )?(cv|resume|application)|closing date)",
                          text, re.I))


def scam_hit(text):
    for pat in C.SCAM:
        for m in re.finditer(pat, text, re.I):
            before = text[max(0, m.start() - 90):m.start()]
            after = text[m.end():m.end() + 40]
            if re.search(C.SCAM_NEGATION, before + " " + after, re.I):
                continue
            return m.group(0)
    return None


# --------------------------------------------------------------------------- classification
def classify(title, body, tags, handle):
    t = title.lower().replace("_", " ")
    b = body.lower().replace("_", " ")
    first = re.sub(r"https?://\S+", " ", b[:900])
    pos = " ".join(raw_positions(body)).lower().replace("_", " ")
    sub_scores = {}
    for sub, chan, kws in C.FIELDS:
        s_title = 0
        s_body = 0
        for kw in kws:
            pat = r"(?<![a-z0-9])%s" % re.escape(kw)
            if re.search(pat, t):
                s_title += 4 if " " in kw.strip() else 3   # multi-word keywords are more specific
            elif pos and re.search(pat, pos):
                s_title += 3 if " " in kw.strip() else 2   # job positions listed in the ad
            elif re.search(pat, b):
                s_body += 1
        sub_scores[sub] = [min(s_title, 6) + min(s_body, 3), chan]
    tag_boost = set()
    for tg in tags:
        sub = C.TAG_TO_SUBFIELD.get(tg)
        if sub and sub in sub_scores and sub not in tag_boost:
            tag_boost.add(sub)
            sub_scores[sub][0] += 2
    chan_score = {}
    for sub, (sc, chan) in sub_scores.items():
        chan_score[chan] = max(chan_score.get(chan, 0), sc)
    for chan, hints in HINTS.items():
        n = sum(1 for h in set(tags) if h in hints)
        chan_score[chan] = chan_score.get(chan, 0) + min(2 * n, 4)
    ngo = (any(re.search(p, first) for p in C.NGO_PHRASES) or any(h in C.NGO_TAGS for h in tags)
           or handle in C.SOURCE_NGO)
    un = any(re.search(p, first) for p in C.UN_PHRASES)
    if ngo:
        chan_score["health"] = chan_score.get("health", 0) + 8
    hint = C.SOURCE_HINTS.get(handle)
    if hint:
        chan_score[hint] = chan_score.get(hint, 0) + 2
    best_chan = max(chan_score, key=lambda c: chan_score[c]) if chan_score else None
    if not best_chan or chan_score[best_chan] < C.MIN_SCORE:
        return None
    weak = set(C.WEAK_SUBFIELDS)
    in_chan = [(sub, sc - (2 if sub in weak else 0), sc) for sub, (sc, ch) in sub_scores.items() if ch == best_chan]
    in_chan.sort(key=lambda x: -x[1])  # stable: config order breaks ties
    fields = [in_chan[0][0]] if in_chan and in_chan[0][2] > 0 else []
    if ngo:
        tag = "UN" if un else "NGO"
        if tag not in fields:
            fields.append(tag)
    if len(fields) < 2:
        others = sorted(((sc, sub) for sub, (sc, ch) in sub_scores.items() if ch != best_chan and sc >= (3 if ngo else 4)),
                        key=lambda x: -x[0])
        if others:
            fields.append(others[0][1])
    if not fields:
        fields = [{"business": "Business", "tech": "Technical", "skilled": "Skilled", "health": "Health"}[best_chan]]
    return {"channel": best_chan, "fields": fields[:2], "ngo": ngo}


# --------------------------------------------------------------------------- duplicates
def norm(s):
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


SKIPLINE = re.compile(r"(deadline|location|apply|experience|education|qualification|degree|requirement|salary|"
                      r"how to|email|phone|tel\b|http|www|@|gender|vacan|posted|company)", re.I)


def position_lines(body):
    """Short lines such as job positions, normalised. Used to spot the same multi-job ad in two channels."""
    out = set()
    for line in body.split("\n"):
        if SKIPLINE.search(line):
            continue
        l = EMOJI.sub("", line).strip()
        l = re.sub(r"^\W*(position\s*\d*\s*[:.\-]?\s*|\d+\s*[.:)\-]\s*)", "", l, flags=re.I)
        l = re.sub(r"[^a-z0-9 ]+", " ", l.lower()).strip()
        words = l.split()
        if 2 <= len(words) <= 9:
            out.add(" ".join(words))
    return out


def raw_positions(body):
    """Short job-position lines, original case (used to sort multi-job ads)."""
    out = []
    for line in body.split("\n"):
        if SKIPLINE.search(line):
            continue
        l = EMOJI.sub("", line).strip()
        l = re.sub(r"^\W*(position\s*\d*\s*[:.\-;]?\s*|\d+\s*[.:)\-]\s*)", "", l, flags=re.I).strip(" :-")
        if 2 <= len(l.split()) <= 9:
            out.append(l)
    return out[:25]


def contacts(text):
    emails = set(e.lower().rstrip(".") for e in re.findall(r"[\w.+-]+@[\w-]+\.[\w.]+", text))
    phones = set(re.sub(r"\D", "", p)[-9:] for p in re.findall(r"(?:\+?251|0)[\s\-]?\d[\d\s\-]{7,}", text))
    return emails | phones


def is_duplicate(title, body, posted):
    tn, bn = norm(title), norm(body)[:500]
    lines = position_lines(body)
    ct = contacts(body)
    for p in posted:
        if p["bn"] == bn:
            return True
        pl = set(p.get("ln", []))
        inter = lines & pl
        if len(inter) >= 3 and len(inter) >= 0.6 * min(len(lines), len(pl)):
            return True
        tr = SequenceMatcher(None, tn, p["tn"]).ratio()
        if ct and ct & set(p.get("ct", [])) and (inter or tr >= 0.8):
            return True
        sm = SequenceMatcher(None, bn, p["bn"])
        if sm.quick_ratio() < 0.6:
            continue
        br = sm.ratio()
        if br >= 0.85 or (br >= 0.6 and tr >= 0.9):
            return True
    return False


# --------------------------------------------------------------------------- decision
def snippet(text):
    return re.sub(r"\s+", " ", text).strip()[:80]


def decide(msg, handle, state, now):
    text = msg["text"]
    if not text.strip():
        return None, "image-only post"
    if msg["date"] and now - msg["date"] > timedelta(days=C.MAX_AGE_DAYS):
        return None, "older than %d days" % C.MAX_AGE_DAYS
    if not looks_like_job(text):
        return None, "not a job ad | " + snippet(text)
    if ethiopic_ratio(text) > C.AMHARIC_MAX_RATIO:
        return None, "mostly Amharic | " + snippet(text)
    body = clean_body(text, handle, display=True)
    ctext = clean_body(text, handle, display=False)
    if deadline_passed(text, now.astimezone(EAT).date()):
        return None, "deadline already passed | " + snippet(text)
    hit = scam_hit(text)
    if hit:
        return None, "scam pattern: %s | %s" % (hit, snippet(text))
    title = extract_title(body)
    place, city_tag = find_place(body)
    has_et = city_tag != "Other" or place in C.OTHER_TOWNS
    if not has_et and re.search(C.FOREIGN, body.lower()):
        return None, "outside Ethiopia | " + snippet(text)
    cls = classify(title, ctext, hashtags(text), handle)
    if not cls:
        return None, "no field match | " + snippet(text)
    if is_duplicate(title, body, state["posted"]):
        return None, "duplicate | " + snippet(text)
    card = extract_card(text, body, title, handle, place)
    tags = ["#%s" % f for f in cls["fields"]]
    if place != "Not stated":
        tags.append("#%s" % ("Ethiopia" if city_tag == "Other" and "ethiopia" in place.lower()
                             and place not in C.OTHER_TOWNS else city_tag))
    return {"title": title, "body": body, "place": place, "city_tag": city_tag, "tags": tags,
            "channel": cls["channel"], "fields": cls["fields"], "date": msg["date"] or now,
            "chan": msg["chan"], "id": msg["id"], "photo": msg["photo"], "card": card}, None


# --------------------------------------------------------------------------- card extraction
BULLET = re.compile(r"^[\s\u2022\u2023\u25E6\u2043\u2219\u00b7\-\*\u2013\u2014>\u25BA\u2192\u25AA\u25AB\u2713\u2714\u27A1]+")
NUMBERED = re.compile(r"^\s*(?:position\s*\d+\s*[:.;\-]?|\d{1,2}\s*[.:)\-;])\s*", re.I)
META_KEYS = ["job type", "employment type", "employment", "deadline date", "deadline", "application deadline",
             "registration deadline", "closing date", "work locations?", "locations?", "place of work", "duty station",
             "salary/compensation", "salary", "compensation", "company", "employer", "categories", "career level",
             "experience level", "number of people required", "applicants needed", "gender", "age requirement",
             "work arrangement", "vacancies", "how to apply", "apply here", "apply now", "apply online", "apply",
             "posted", "until", "duration of the contract", "pay & contract", "salary and benefit", "work schedule",
             "daily wage", "contact", "email", "phone", "read detail", "details on ethiojobs"]
META = re.compile(r"^\W*(%s)\b[^:\n]{0,25}[:\-]" % "|".join(META_KEYS), re.I)
_END = r"\s*(?:[:\-\u2013]|$)"
HEAD_ABOUT = re.compile(r"^(?:job |position |role )?(?:description|summary|overview)%s|^about (?:the )?(?:position|role|job)%s" % (_END, _END), re.I)
HEAD_RESP = re.compile(r"^(?:key |main |major )?(?:roles? (?:and|&) )?(?:responsibilities|responsibility|duties|tasks)%s|^what you.ll do%s|^role%s|^main responsibilities%s" % (_END, _END, _END, _END), re.I)
HEAD_REQ = re.compile(
    r"^education\s*(?:and|&)\s*experience%(e)s"
    r"|^(?:minimum |candidate |job |key |educational )?(?:requirements?|qualifications?)(?: (?:and|&) (?:requirements?|experience|qualifications?))?%(e)s"
    r"|^education(?:al)?(?: (?:qualifications?|requirements?))?%(e)s|^degree%(e)s|^(?:work |years of )?experience%(e)s"
    r"|^skills%(e)s|^who you are%(e)s" % {"e": _END}, re.I)
TITLE_WORDS = re.compile(r"\b(officer|manager|engineer|assistant|specialist|coordinator|director|accountant|developer|analyst|expert|"
                         r"supervisor|technician|driver|secretary|cashier|teller|nurse|lecturer|instructor|head|advisor|adviser|"
                         r"representative|promoter|operator|clerk|guard|cook|waiter|designer|auditor|worker|keeper|handler|"
                         r"controller|mechanic|electrician|administrator|reporter|editor|producer|lawyer|attorney|intern|"
                         r"consultant|trainer|teacher|pharmacist|physician|midwife|cleaner|architect|surveyor|foreman|mobili[sz]er|associate|"
                         r"executive|agent|rider|inspector|scout|secretary)s?\b", re.I)
TRUNC = "(see the original post for full details)"
PLACEHOLDER_SALARY = re.compile(r"^(monthly|fixed|attractive|daily|weekly|yearly|as per.*|one-time|\(one-time\))$", re.I)


def _item(t, n=115):
    t = re.sub(r"\s+", " ", BULLET.sub("", t)).strip(" .;:-")
    if len(t) > n:
        cut = t[:n]
        t = cut[:cut.rfind(" ")] if " " in cut else cut
        t = t.rstrip(" ,.;:-") + "..."
    return t


def _split_items(lines):
    out = []
    for ln in lines:
        for part in re.split(r"(?<=[a-z0-9\)])\.(?=[A-Z])|;\s+|\.\s+(?=[A-Z])", ln):
            it = _item(part)
            if len(it) >= 6 and not re.match(r"^\d+\s*[:.)]\s*\S+$", it) and len(it.split()) > 1:
                out.append(it)
    return out


def _sentences(text, n=300):
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= n:
        return text
    cut = text[:n]
    end = max(cut.rfind(". "), cut.rfind("; "))
    if end > n * 0.5:
        return cut[:end + 1]
    cut = cut[:cut.rfind(" ")] if " " in cut else cut
    return cut.rstrip(" ,.;:-") + "..."


def find_deadline(text):
    m = re.search(r"(deadline|closing date|closes?|last date|registration deadline|application deadline)[^\n:]{0,25}[:\-]\s*([^\n]+)", text, re.I)
    return parse_date_str(m.group(2)) if m else None


def fmt_short_date(d):
    return "%s %d, %d" % (d.strftime("%b"), d.day, d.year)


def find_employer(raw, body, title):
    m = re.search(r"(?im)^\W*(?:company|employer|organization|organisation)\s*[:\-]\s*([^\n|]{2,70})", raw)
    if m:
        return _emp(m.group(1))
    lines = [l.strip() for l in raw.split("\n") if l.strip()]
    if len(lines) > 1:
        m = re.match(r"^at\s+(.{3,80})$", lines[1], re.I)
        if m:
            return _emp(m.group(1))
    blines = [l.strip() for l in body.split("\n") if l.strip()]
    for i, l in enumerate(blines):
        if re.search(r"verified company", l, re.I):
            block = []
            for p in reversed(blines[:i]):
                if len(p) > 60 or p.endswith(".") or re.search(r"[:]", p):
                    break
                block.insert(0, p)
                if len(block) == 4:
                    break
            if block:
                return _emp(" ".join(block))
    t = EMOJI.sub("", title).strip()
    m = re.match(r"^.{3,}?\s\u2014\s(.{3,60})$", t)
    if m:
        return _emp(m.group(1))
    for pat in (r"^(.*?)\s*[\u2013\u2014-]\s*\d+\s+[^|]{0,90}?\b(?:vacanc\w+|positions?)\b",
                r"^\[?\s*new\s*\]?\s*jobs?\s+by\s+(.*?)\s*(?:[|]|$)",
                r"^(?:now hiring|hiring|vacancy)\s*[|:\-]\s*(.+)$",
                r"^(.*?)\s*[-\u2013\u2014]\s*vacancy announcement",
                r"^(.*?)\s+(?:new\s+)?(?:job\s+)?vacanc(?:y|ies)\b"):
        m = re.match(pat, t, re.I)
        if m and 2 < len(m.group(1).strip()) <= 70:
            return _emp(m.group(1))
    stop = re.compile(r"^(We|The|Applicants?|Candidates?|Interested|Qualified|You|Our|This|To|For|In|At|On|With|As|If|When|It)\b")
    for l in blines[:14]:
        l = EMOJI.sub("", l).strip()
        for pat in (r"^([A-Z][\w&.'\u2019\- ]{2,50}?)\s+is\s+(?:a|an|one of)\b",
                    r"^([A-Z][\w&.'\u2019\- ]{2,50}?)\s+(?:is|are)\s+(?:currently\s+)?(?:looking|seeking|hiring|inviting|recruiting|in need)",
                    r"^([A-Z][\w&.'\u2019\- ]{2,50}?)\s+(?:would like to invites?|invites?|is pleased)"):
            m = re.match(pat, l)
            if m:
                name = m.group(1).strip()
                if len(name.split()) <= 7 and not stop.match(name):
                    return _emp(name)
                break
    return None


def _emp(s):
    s = re.sub(r"\s+", " ", EMOJI.sub("", s)).strip(" ,:;-|")
    if s.endswith(".") and not re.search(r"(?:\b[A-Za-z]\.){2,}$", s):
        s = s.rstrip(". ")
    s = re.sub(r"^(the|at)\s+", "", s, flags=re.I)
    if re.search(r"\w-\s+[A-Z]", s):
        first, last = re.split(r"\w-\s+(?=[A-Z])", s, maxsplit=1)[0], re.split(r"-\s+", s)[-1]
        if re.search(r"\b(zero|year|experience|fresh|graduate|urgent|new|hot)\b", first, re.I):
            s = last.strip()
    return s[:60] if len(s) >= 2 else None


def find_salary(raw):
    m = re.search(r"(?im)^\W*(?:salary|compensation|pay|wage|daily wage)[^\n:]{0,25}[:\-]\s*([^\n]+)", raw)
    if not m:
        return None
    v = re.sub(r"\s+", " ", m.group(1)).strip(" .")
    if re.search(r"\d", v) or re.search(r"negotiable|as per", v, re.I):
        if not PLACEHOLDER_SALARY.match(v):
            return v[:45]
    return None


def find_apply(ctext, handle):
    """Best apply link (https or Telegram contact), an email, and a phone number."""
    bad = re.compile(r"(t\.me/joinchat|t\.me/\+|facebook\.com|fb\.me|instagram\.com|tiktok\.com|youtube\.com|youtu\.be|"
                     r"twitter\.com|x\.com/|linkedin\.com/company)", re.I)
    apply_line = re.compile(r"(apply|details|view|click|link|read|submit|register)", re.I)
    cands = []
    for line in ctext.split("\n"):
        for u in re.findall(r"https?://[^\s<>\"']+", line):
            u = u.rstrip(".,;:)!?\u2026")
            host_path = re.sub(r"^https?://", "", u).split("/", 1)
            if bad.search(u) or len(u) > 400:
                continue
            if len(host_path) < 2 or not host_path[1].strip("/?"):
                continue                                   # bare home page, not a job page
            cands.append((0 if apply_line.search(line) else 1, u))
        if apply_line.search(line):
            for h in re.findall(r"(?<![\w/])@([A-Za-z][A-Za-z0-9_]{4,31})\b", line):
                if h.lower() != handle.lower() and "@" + h.lower() not in ("@gmail",):
                    cands.append((0, "https://t.me/%s" % h))
    cands.sort(key=lambda x: x[0])
    url = cands[0][1] if cands else None
    emails = [e.rstrip(".") for e in re.findall(r"[\w.+-]+@[\w-]+\.[\w.]+", ctext)]
    email = emails[0] if emails else None
    pm = re.search(r"(?<!\d)(?:\+?251[\s\-]?|0)\d[\d\s\-]{7,12}\d(?!\d)", ctext)
    phone = re.sub(r"\s+", " ", pm.group(0)).strip() if pm else None
    return url, email, phone


def _clean_about(about, employer):
    """Remove leftovers that sources glue onto descriptions: company name, Verified Company, Summary of Job."""
    if not about:
        return about
    a = re.sub(r"(?i)\bverified company\b\s*", "", about)
    if employer:
        a = re.sub(r"(?i)\s*%s\s*$" % re.escape(employer), "", a)
        a = re.sub(r"(?i)\s*%s\s*(\.{3}|\u2026)?\s*$" % re.escape(employer), "", a)
    m = re.search(r"(?i)\b(summary of job|job summary|position summary)\s*:?\s*", a[:260])
    if m and m.start() < 230:
        a = a[m.end():]
    a = re.sub(r"(?i)^position title\b[^.]{0,80}?\bwork unit\s*:\s*[^.]{0,80}?\s+(?=[A-Z])", "", a)
    a = re.sub(r"\s+", " ", a).strip(" .\u2026")
    return _sentences(a, 320) if len(a) >= 25 else ""


def extract_card(raw, body, title, handle, place):
    truncated = TRUNC in body
    work = body.replace(TRUNC, "")
    secs = {"about": [], "resp": [], "req": []}
    free, cur = [], None
    title_clean = re.sub(r"\s+", " ", EMOJI.sub("", title)).strip().lower()
    numbered_titles, bullet_titles = [], []
    for ln in work.split("\n"):
        line = EMOJI.sub("", ln).strip()
        if not line:
            continue
        st = BULLET.sub("", line).strip()
        if (not st or re.sub(r"\s+", " ", st).lower() == title_clean or is_hashtag_line(st)
                or re.match(r"^https?://\S+$", st)):
            continue
        if META.match(st):
            cur = None
            continue
        head = None
        for key, rx in (("about", HEAD_ABOUT), ("resp", HEAD_RESP), ("req", HEAD_REQ)):
            m = rx.match(st)
            if m:
                head = (key, st[m.end():].strip(" :-\u2013"))
                break
        if head:
            cur = head[0]
            if head[1]:
                secs[cur].append(st if cur == "req" else head[1])
            continue
        is_num = bool(NUMBERED.match(line))
        is_bul = bool(re.match(r"^\s*[\u2022\u00b7\-\*\u2713\u2714\u27A1\u25AA\u25BA]", line)) or bool(re.match(r"^[\U0001F000-\U0001FFFF\u2600-\u27BF]", ln.strip()))
        short = len(st.split()) <= 9
        if short and re.match(r"^\s*position\s*\d+", line, re.I):
            numbered_titles.append(NUMBERED.sub("", st).strip(" :-"))
        elif short and TITLE_WORDS.search(st):
            if is_num:
                numbered_titles.append(NUMBERED.sub("", st).strip(" :-"))
            elif is_bul:
                bullet_titles.append(st)
        if cur:
            secs[cur].append(st)
        else:
            free.append(st)
    multi = len(numbered_titles) >= 2 or len(bullet_titles) >= 3
    positions = []
    if multi and not secs["resp"]:
        src = numbered_titles if len(numbered_titles) >= 2 else bullet_titles
        positions = [_item(NUMBERED.sub("", p)) for p in src if len(_item(p)) >= 4][:30]
    about = ""
    if not multi:
        if secs["about"]:
            about = _sentences(" ".join(secs["about"]))
        else:
            prose = [f for f in free if len(f) >= 50 and not f.endswith(":") and not re.match(r"^at\s+\S", f, re.I)
                     and not re.search(r"\b(e-?mail|apply|send your|submit|subject line|curriculum|cover letter)\b", f, re.I)]
            if prose:
                about = _sentences(" ".join(prose[:2]))
    glued = re.compile(r"\b(?:(?:Key|Must-Have|Minimum|Education|Educational|Language|Other|Work|Years of Work)\s+)?"
                       r"(?:Requirements|Qualifications|Experience)(?:\s+and\s+Experience)?(?=[A-Z0-9])")
    secs = {k: [glued.sub("", l) for l in v] for k, v in secs.items()}
    resp = [] if multi else _split_items(secs["resp"])[:5]
    req = _split_items(secs["req"])[: (2 if multi else 6)]
    if truncated:
        resp = [r for r in resp if not re.search(r"\b(of|in|and|or|with|to|for|the|a|an|at|on)$", r)]
        req = [r for r in req if not re.search(r"\b(of|in|and|or|with|to|for|the|a|an|at|on)$", r)]
    raw_l = raw
    jt = None
    for pat, lab in ((r"full[- ]?time", "Full-time"), (r"part[- ]?time", "Part-time"), (r"contract(?:ual)?", "Contract"),
                     (r"permanent", "Permanent"), (r"intern(?:ship)?\b", "Internship"), (r"temporary", "Temporary"),
                     (r"freelance", "Freelance"), (r"volunteer", "Volunteer")):
        if re.search(r"\b%s\b" % pat, raw_l, re.I):
            jt = lab
            break
    wm = None
    for pat, lab in ((r"on[- ]?site", "On-site"), (r"hybrid", "Hybrid"), (r"remote", "Remote")):
        if re.search(r"\b%s\b" % pat, raw_l, re.I):
            wm = lab
            break
    url, email, phone = find_apply(body, handle)
    employer = find_employer(raw, work, title)
    about = _clean_about(about, employer)
    return {"employer": employer, "job_type": jt, "work_mode": wm,
            "deadline": find_deadline(raw), "salary": find_salary(raw), "about": about, "resp": resp, "req": req,
            "positions": positions, "apply_url": url, "apply_email": email, "apply_phone": phone,
            "verified": bool(re.search(r"verified company", raw, re.I)), "truncated": truncated}


# --------------------------------------------------------------------------- formatting and posting
def esc(s):
    return html.escape(s, quote=False)


def fmt_date(dt):
    d = dt.astimezone(EAT)
    return "%d %s" % (d.day, d.strftime("%b %Y"))


def vis_len(marked_up):
    """Length Telegram counts: text after removing tags and decoding entities."""
    return len(html.unescape(re.sub(r"<[^>]+>", "", marked_up)))


def trim(text, n):
    if len(text) <= n:
        return text
    cut = text[:n]
    nl = cut.rfind("\n")
    if nl > n * 0.6:
        cut = cut[:nl]
    return cut.rstrip() + "\n..."


def _bullets(items):
    return "\n".join("\u2022 %s" % esc(i) for i in items)


def pretty_field(tag):
    """SewingOperator -> Sewing Operator (acronyms such as ICT or HR stay as they are)."""
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", tag)


def long_date(d):
    return "%s %d, %d" % (d.strftime("%B"), d.day, d.year)


def build_text(job, limit, route_note=""):
    """Job card in the BUIWORK layout: title, field | place, employer, labelled lines, about, tags, source, date."""
    c = job["card"]
    blocks = ["%s<b>%s</b>" % (route_note, esc(job["title"]))]
    head = []
    if job["fields"]:
        head.append(esc(pretty_field(job["fields"][0])))
    if job["place"] != "Not stated":
        head.append(esc(job["place"]))
    if head:
        blocks.append(" | ".join(head))
    if c["employer"]:
        blocks.append("<b>%s</b>" % esc(c["employer"]))
    if c["verified"]:
        blocks.append("\u2705 Verified company (per source)")
    loc = esc(job["place"]) if job["place"] != "Not stated" else ""
    if c["work_mode"]:
        loc = ("%s (%s)" % (loc, c["work_mode"])) if loc else c["work_mode"]
    if loc:
        blocks.append("\U0001F4CD Location: " + loc)
    if c["deadline"]:
        blocks.append("\U0001F5D3 Deadline: " + long_date(c["deadline"]))
    if c["job_type"]:
        blocks.append("\u23F0 Job Type: " + c["job_type"])
    if c["salary"]:
        blocks.append("\U0001F4B0 Salary: " + esc(c["salary"]))
    details = getattr(C, "CARD_SHOW_DETAILS", True)
    if details and c["positions"]:
        shown = c["positions"][:8]
        more = len(c["positions"]) - len(shown)
        txt = "\U0001F4CB Open Positions:\n" + _bullets(shown)
        if more > 0:
            txt += "\n\u2022 +%d more in the original post" % more
        blocks.append(txt)
    if c["about"]:
        about = c["about"]
        if c["truncated"] and not about.endswith((".", "!", "?", "...")):
            about += "..."
        blocks.append("\u2139\uFE0F About the Role:\n" + esc(about))
    if details and c["resp"]:
        blocks.append("\u2705 Key Responsibilities:\n" + _bullets(c["resp"]))
    if details and c["req"]:
        blocks.append("\U0001F393 Requirements:\n" + _bullets(c["req"]))
    if not c["apply_url"]:
        how = [esc(x) for x in (c["apply_email"], c["apply_phone"]) if x]
        if how:
            blocks.append("\U0001F4E9 How to Apply: " + "  \u00b7  ".join(how))
    if c["truncated"]:
        blocks.append("<i>The source shortened this post. See the original for full details.</i>")
    src = 'Source: <a href="https://t.me/%s">@%s</a>' % (job["chan"], job["chan"])
    hub = getattr(C, "HUB_CHAT", "").strip()
    if hub:
        src += ' | <a href="https://t.me/%s">%s</a>' % (hub.lstrip("@"), esc(hub))
    src += " | #buiwork"
    blocks.append((" ".join(job["tags"]) + "\n" if job["tags"] else "") + src)
    blocks.append("Posted: %s" % fmt_date(job["date"]))
    text = "\n\n".join(blocks)
    if getattr(C, "CARD_ORIGINAL_QUOTE", False):
        room = limit - vis_len(text) - 60
        if room >= 250:
            text += "\n\n\U0001F4C4 <b>Original post</b>\n<blockquote expandable>%s</blockquote>" % esc(trim(job["body"], room))
    return text


def _btn(text, url, style=None):
    b = {"text": text, "url": url}
    if style and getattr(C, "BUTTON_COLORS", True):
        b["style"] = style          # "success" = green, "primary" = blue
    return b


def strip_styles(markup):
    return {"inline_keyboard": [[{k: v for k, v in b.items() if k != "style"} for b in row]
                                for row in markup["inline_keyboard"]]}


def build_markup(job, hub=False):
    url = "https://t.me/%s/%d" % (job["chan"], job["id"])
    rows = []
    if job["card"]["apply_url"]:
        rows.append([_btn("Apply Now", job["card"]["apply_url"], "success")])
        rows.append([_btn("View Original Vacancy", url)])
    else:
        rows.append([_btn("View original & apply", url, "success")])
    if hub:
        target = C.CHANNELS[job["channel"]].lstrip("@")
        rows.append([_btn(getattr(C, "SIMILAR_BUTTON_TEXT", "View similar jobs"), "https://t.me/%s" % target, "primary")])
    else:
        extra = [_btn(t, u) for t, u in getattr(C, "EXTRA_BUTTONS", [])]
        if extra:
            rows.append(extra)
    return {"inline_keyboard": rows}


# --------------------------------------------------------------------------- expiry
def expired_text(e):
    """Compact card that replaces a job post once its deadline has passed."""
    lines = ["\u26D4 <b>EXPIRED</b>  \u00b7  the deadline was %s" % esc(e["dl_txt"]), "<s>%s</s>" % esc(e["ti"])]
    meta = []
    if e.get("em"):
        meta.append("\U0001F3E2 " + esc(e["em"]))
    if e.get("pl"):
        meta.append("\U0001F4CD " + esc(e["pl"]))
    if meta:
        lines.append("   ".join(meta))
    if e.get("tg"):
        lines.append(esc(e["tg"]))
    foot = []
    if e.get("pd"):
        foot.append("\U0001F5D3 Posted " + esc(e["pd"]))
    if e.get("sc"):
        foot.append('Source: <a href="https://t.me/%s">@%s</a>' % (e["sc"], e["sc"]))
    if foot:
        lines.append("  \u00b7  ".join(foot))
    return "\n".join(lines)


def expire_edit(token, e, dl):
    """Edit one post into its EXPIRED version. Returns (done, message)."""
    e = dict(e, dl_txt=fmt_short_date(dl))
    photo = e.get("k") == "photo"
    payload = {"chat_id": e["c"], "message_id": e["m"], "parse_mode": "HTML"}
    payload["caption" if photo else "text"] = expired_text(e)
    if not photo:
        payload["disable_web_page_preview"] = True
    if e.get("f"):
        payload["reply_markup"] = {"inline_keyboard": [[_btn(
            getattr(C, "SIMILAR_BUTTON_TEXT", "View similar jobs"), "https://t.me/%s" % e["f"].lstrip("@"), "primary")]]}
    for _ in range(2):
        ok, data = tg_call(token, "editMessageCaption" if photo else "editMessageText", payload)
        desc = data.get("description", "") or ""
        if ok or "not modified" in desc:
            return True, "edited"
        if "style" in desc.lower() and payload.get("reply_markup"):
            payload["reply_markup"] = strip_styles(payload["reply_markup"])
            continue
        if data.get("error_code") == 429:
            time.sleep(data.get("parameters", {}).get("retry_after", 5) + 1)
            continue
        if any(k in desc for k in ("message to edit not found", "MESSAGE_ID_INVALID", "can't be edited", "chat not found")):
            return True, "gone (%s)" % desc
        return False, desc
    return False, "rate limited"


def track_live(state, chat, mid, kind, job):
    dl = job["card"]["deadline"]
    if not dl or not mid:
        return
    state["live"].append({"c": chat, "m": mid, "k": kind, "dl": dl.isoformat(), "ti": job["title"],
                          "em": job["card"]["employer"] or "", "pl": "" if job["place"] == "Not stated" else job["place"],
                          "tg": " ".join(job["tags"]), "sc": job["chan"], "pd": fmt_date(job["date"]),
                          "f": C.CHANNELS[job["channel"]]})


def expire_due(token, state, now, dry=False):
    """Mark every tracked post whose deadline has passed (East Africa Time) as EXPIRED."""
    if not getattr(C, "EXPIRE_ENABLED", True):
        return 0
    today = now.astimezone(EAT).date()
    cap = getattr(C, "MAX_EDITS_PER_RUN", 40)
    done, keep = 0, []
    for e in state["live"]:
        try:
            dl = date.fromisoformat(e["dl"])
        except (ValueError, KeyError):
            continue
        if dl >= today:
            keep.append(e)
            continue
        if done >= cap:
            keep.append(e)
            continue
        if dry:
            print("    would mark EXPIRED: %s in %s (deadline %s)" % (e["ti"][:50], e["c"], dl))
            done += 1
            keep.append(e)
            continue
        ok, msg = expire_edit(token, e, dl)
        if ok:
            done += 1
            print("    EXPIRED: %s in %s [%s]" % (e["ti"][:50], e["c"], msg))
        else:
            e["x"] = e.get("x", 0) + 1
            print("    ! could not mark expired %s in %s (%s)" % (e["ti"][:40], e["c"], msg))
            if e["x"] < 5:
                keep.append(e)
        time.sleep(getattr(C, "SECONDS_BETWEEN_EDITS", 3.5))
    if not dry:
        state["live"] = keep
    return done


def tg(token, method, payload):
    url = "https://api.telegram.org/bot%s/%s" % (token, method)
    for _ in range(4):
        r = requests.post(url, json=payload, timeout=30)
        try:
            data = r.json()
        except ValueError:
            data = {}
        if r.status_code == 200 and data.get("ok"):
            return data
        if r.status_code == 429:
            time.sleep(data.get("parameters", {}).get("retry_after", 5) + 1)
            continue
        raise RuntimeError("Telegram %s failed: %s %s" % (method, r.status_code, data.get("description", "")))
    raise RuntimeError("Telegram %s failed after retries" % method)


def tg_call(token, method, payload):
    """Single Telegram call that never raises: returns (ok, data)."""
    try:
        r = requests.post("https://api.telegram.org/bot%s/%s" % (token, method), json=payload, timeout=20)
        data = r.json()
    except (requests.RequestException, ValueError):
        return False, {"description": "no valid answer from Telegram"}
    return bool(data.get("ok")), data


def preflight(token, chats):
    """Check the bot token and that the bot can post in every target chat. Prints what is wrong."""
    ok, me = tg_call(token, "getMe", {})
    if not ok:
        print("!! BOT_TOKEN was rejected by Telegram (%s). Re-create the BOT_TOKEN secret with the token from BotFather."
              % me.get("description"))
        return False
    bot = me["result"]
    print("Bot token OK: @%s" % bot.get("username"))
    good = True
    for chat in chats:
        ok, data = tg_call(token, "getChat", {"chat_id": chat})
        if not ok:
            print("!! %s: Telegram says '%s'. Check: the username is spelled exactly right and starts with @, the "
                  "channel is Public (not Private), and it exists." % (chat, data.get("description")))
            good = False
            continue
        ok, m = tg_call(token, "getChatMember", {"chat_id": chat, "user_id": bot["id"]})
        if not ok:
            print("!! %s was found, but the bot is not an admin there (%s). Add @%s as administrator with Post Messages."
                  % (chat, m.get("description"), bot.get("username")))
            good = False
            continue
        st = m["result"].get("status")
        if st not in ("administrator", "creator"):
            print("!! %s: the bot is only '%s'. Make @%s an administrator with Post Messages."
                  % (chat, st, bot.get("username")))
            good = False
        elif st == "administrator" and m["result"].get("can_post_messages") is False:
            print("!! %s: the bot is an admin but cannot post. Turn on 'Post Messages' for @%s."
                  % (chat, bot.get("username")))
            good = False
        else:
            print("   OK: %s (bot can post)" % chat)
    return good


def post_job(token, chat, job, route_note="", hub=False):
    """Posts one job. Returns (message_id, "text" or "photo")."""
    markup = build_markup(job, hub)

    def send(method, payload):
        nonlocal markup
        try:
            return tg(token, method, dict(payload, reply_markup=markup))
        except RuntimeError as e:
            if "style" in str(e).lower():                 # old Bot API: send plain buttons instead
                markup = strip_styles(markup)
                return tg(token, method, dict(payload, reply_markup=markup))
            raise

    if job["photo"]:
        caption = build_text(job, 1000, route_note)
        if vis_len(caption) <= 1020:
            try:
                data = send("sendPhoto", {"chat_id": chat, "photo": job["photo"], "caption": caption, "parse_mode": "HTML"})
                return data["result"]["message_id"], "photo"
            except RuntimeError as e:
                print("    photo post failed, sending text only (%s)" % e)
    text_payload = lambda: {"chat_id": chat, "text": build_text(job, 3900, route_note), "parse_mode": "HTML",
                            "disable_web_page_preview": True}
    try:
        data = send("sendMessage", text_payload())
    except RuntimeError as e:
        if "BUTTON_URL_INVALID" in str(e) and job["card"]["apply_url"]:
            job["card"]["apply_url"] = None        # a bad apply link must not stop the post
            markup = build_markup(job, hub)
            data = send("sendMessage", text_payload())
        else:
            raise
    return data["result"]["message_id"], "text"


# --------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--backfill", type=int, default=int(os.environ.get("BACKFILL") or 0))
    ap.add_argument("--only")
    ap.add_argument("--check", action="store_true", help="only check the token and channels, then stop")
    ap.add_argument("--fixture", help="parse this saved HTML file instead of fetching (testing)")
    args = ap.parse_args()
    dry = args.dry_run or os.environ.get("DRY_RUN", "").lower() == "true"
    token = os.environ.get("BOT_TOKEN", "")
    test_chat = os.environ.get("TEST_CHAT", "").strip()
    admin = os.environ.get("ADMIN_CHAT", "").strip()
    hub_chat = getattr(C, "HUB_CHAT", "").strip()
    if not dry and not token:
        sys.exit("BOT_TOKEN is not set (use --dry-run to test without it)")

    if not dry:
        targets = [test_chat] if test_chat else list(C.CHANNELS.values()) + ([hub_chat] if hub_chat else [])
        print("Posting to: %s" % ", ".join(targets))
        if not preflight(token, targets):
            sys.exit("Stopping: fix the problem(s) marked !! above, then run again. Nothing was posted.")
    if args.check:
        return

    state = load_state()
    now = datetime.now(timezone.utc)
    posted_n = 0
    reasons = {}
    summary = []

    sources = sorted(C.SOURCES)
    if args.only:
        sources = [s for s in sources if s[1].lower() == args.only.lower()]
    for tier, handle in sources:
        if posted_n >= C.MAX_POSTS_PER_RUN:
            print("Reached %d posts this run, the rest waits for the next run." % C.MAX_POSTS_PER_RUN)
            break
        if args.fixture:
            with open(args.fixture, encoding="utf-8") as f:
                page = f.read()
        else:
            page = fetch_page(handle)
            time.sleep(2)
        msgs = parse_page(page) if page else []
        if not msgs:
            print("- %s (tier %d): no posts found (no web preview, wrong handle, or empty)" % (handle, tier))
            summary.append((handle, 0, 0))
            last_ok = state["seen_ok"].get(handle)
            if last_ok and admin and token and not dry:
                hours = (now - datetime.fromisoformat(last_ok)).total_seconds() / 3600
                today_s = now.date().isoformat()
                if hours >= C.SILENT_ALERT_HOURS and state["alerted"].get(handle) != today_s:
                    try:
                        tg(token, "sendMessage", {"chat_id": admin, "text": "Source @%s has returned nothing for %d hours." % (handle, hours)})
                        state["alerted"][handle] = today_s
                    except RuntimeError:
                        pass
            continue
        state["seen_ok"][handle] = now.isoformat()
        msgs.sort(key=lambda m: m["id"])
        last = state["last_id"].get(handle)
        if last is None:
            new = msgs[-args.backfill:] if args.backfill > 0 else []
            state["last_id"][handle] = msgs[-1]["id"]
            if not new:
                print("- %s (tier %d): first look, %d posts on the page marked as seen (use --backfill to post some)" % (handle, tier, len(msgs)))
                summary.append((handle, len(msgs), 0))
                continue
        else:
            new = [m for m in msgs if m["id"] > last]
        print("- %s (tier %d): %d new posts" % (handle, tier, len(new)))
        got = 0
        for m in new:
            if posted_n >= C.MAX_POSTS_PER_RUN:
                break
            job, why = decide(m, handle, state, now)
            if not job:
                key = why.split("|")[0].split(":")[0].strip()
                reasons[key] = reasons.get(key, 0) + 1
                print("    skip #%d: %s" % (m["id"], why))
                state["last_id"][handle] = max(state["last_id"].get(handle, 0), m["id"])
                continue
            chat = test_chat or C.CHANNELS[job["channel"]]
            note = "\U0001F9EA Route: %s | %s\n" % (C.CHANNELS[job["channel"]], ", ".join(job["fields"])) if test_chat else ""
            print("    POST #%d -> %s | %s | %s | %s" % (m["id"], C.CHANNELS[job["channel"]], job["title"], job["place"], " ".join(job["tags"])))
            if dry:
                print(build_text(job, 3900, note).replace("</blockquote>", "</blockquote>"))
                if hub_chat or test_chat:
                    print("    + Hub copy with extra button: %s -> https://t.me/%s" % (
                        getattr(C, "SIMILAR_BUTTON_TEXT", "View similar jobs"), C.CHANNELS[job["channel"]].lstrip("@")))
                print("    " + "-" * 50)
            else:
                try:
                    mid, kind = post_job(token, chat, job, note)
                except RuntimeError as e:
                    print("    ! could not post to %s (%s); will retry next run" % (chat, e))
                    state["last_id"][handle] = m["id"] - 1
                    break
                track_live(state, chat, mid, kind, job)
                time.sleep(C.SECONDS_BETWEEN_POSTS)
                if test_chat or hub_chat:
                    target = test_chat or hub_chat
                    try:
                        mid2, kind2 = post_job(token, target, job, "\U0001F9EA Hub copy\n" if test_chat else "", hub=True)
                        track_live(state, target, mid2, kind2, job)
                    except RuntimeError as e:
                        print("    ! could not post the Hub copy to %s (%s)" % (target, e))
                    time.sleep(C.SECONDS_BETWEEN_POSTS)
            state["posted"].append({"t": now.isoformat(), "tn": norm(job["title"]), "bn": norm(job["body"])[:500],
                                    "ln": sorted(position_lines(job["body"]))[:40],
                                    "ct": sorted(contacts(job["body"]))[:6], "src": handle, "ch": job["channel"]})
            state["last_id"][handle] = max(state["last_id"].get(handle, 0), m["id"])
            posted_n += 1
            got += 1
            if not dry:
                save_state(state)
        summary.append((handle, len(new), got))

    expired = expire_due(token, state, now, dry)
    if not dry:
        save_state(state)
    print("\n== Summary ==")
    for h, n, g in summary:
        print("  %-22s new=%-3d posted=%d" % (h, n, g))
    if reasons:
        print("  skipped: " + ", ".join("%s=%d" % kv for kv in sorted(reasons.items(), key=lambda x: -x[1])))
    print("  total posted this run: %d%s" % (posted_n, " (dry run, nothing sent)" if dry else ""))
    print("  posts marked EXPIRED this run: %d  |  posts being watched: %d" % (expired, len(state["live"])))


if __name__ == "__main__":
    main()
