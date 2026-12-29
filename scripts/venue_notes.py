"""Once a week, look for news on the venues' own websites: closed, reopening, moving, on a break.

Runs on GitHub (.github/workflows/venue-notes.yml). It never changes a note itself. New sentences go into
issue.md, which the workflow opens as an issue, so the owner gets an email and can edit the "note" of that
venue in showtimes.json. Sentences already reported are remembered in venue_news_seen.json.
"""
import datetime as dt
import json
import os
import re
import time

from playwright.sync_api import sync_playwright

from refresh import TODAY, UA, allowed, norm

PAGES = {
    "eg": ["https://www.wflmseattle.com/"],
    "be": ["https://thebeacon.film/"],
    "ce": ["https://central-cinema.com/"],
    "si": ["https://www.siff.net/", "https://www.siff.net/cinema/cinema-venues"],
    "nw": ["https://nwfilmforum.org/", "https://nwfilmforum.org/calendar/"],
    "gi": ["https://grandillusioncinema.org/", "https://grandillusioncinema.org/moving/"],
    "ta": ["https://filmcenter.tasveer.org/"],
    "mb": ["https://www.majesticbay.com/"],
    "co": ["https://clockoutlounge.com/"],
    "qf": ["https://qualityfleacenter.com/", "https://qualityfleacenter.com/news"],
}
NEWS = re.compile(
    r"\b(temporarily|permanently) clos|\b(is|are|be|remain|currently|now) closed\b|\bclosed (for|until|through|from|on|due)\b|\bclosing (our|its|the|for|down)\b"
    r"|\bre-?open|\bgrand opening\b|\b(winter|summer|holiday|spring) (break|closure)\b|\bon (a )?(short |brief )?(break|hiatus)\b|\bhiatus\b"
    r"|\brenovat|\bremodel|\brelocat|\bmoving (to|into)\b|\bnew (location|home|address|owner|ownership|management)\b|\blong[- ]term lease\b", re.I)
# The sentence must be about the place, or a film's synopsis ("a closed town") would count as news.
PLACE = re.compile(r"\b(we|we[’']re|we[’']ll|our|us|theat(er|re)s?|cinemas?|lounge|venue|box office|building|screens?|siff|uptown|downtown|film center|film forum|egyptian|beacon|grand illusion|tasveer|majestic|varsity)\b", re.I)
# These are clear enough by themselves, as in the calendar entry "NWFF Winter Break".
CLEAR = re.compile(r"\b(winter|holiday) (break|closure)\b|\b(temporarily|permanently) closed\b|\bgrand (re-?)?opening\b|\bon hiatus\b", re.I)
NOT = re.compile(r"closed[- ]caption", re.I)
FILE = "scripts/venue_news_seen.json"


def sentences(body):
    for line in body.split("\n"):
        for s in re.split(r"(?<=[.!?])\s+", line.strip()):
            s = re.sub(r"\s+", " ", s)
            if 10 <= len(s) <= 400 and (CLEAR.search(s) or NEWS.search(s) and PLACE.search(s)) and not NOT.search(s):
                yield s[:300]


def main():
    with open("showtimes.json", encoding="utf-8") as f:
        theaters = json.load(f)["theaters"]
    seen = {}
    if os.path.exists(FILE):
        with open(FILE, encoding="utf-8") as f:
            seen = json.load(f)
    news, unread = {}, []
    with sync_playwright() as p:
        b = p.chromium.launch()
        c = b.new_context(user_agent=UA, timezone_id="America/Los_Angeles")
        for tid, urls in PAGES.items():
            old = seen.setdefault(tid, {})
            for url in urls:
                try:
                    if not allowed(url):
                        raise RuntimeError("robots.txt asks not to read it")
                    g = c.new_page()
                    r = g.goto(url, timeout=60000)
                    g.wait_for_timeout(6000)
                    if r.status >= 400:
                        raise RuntimeError(f"status {r.status}")
                    found = list(dict.fromkeys(sentences(g.inner_text("body"))))
                    g.close()
                except Exception as e:
                    unread.append(f"{url} ({str(e).splitlines()[0][:80]})")
                    continue
                for s in found:
                    if norm(s) not in {norm(k) for k in old}:
                        news.setdefault(tid, []).append((s, url))
                    old[next((k for k in old if norm(k) == norm(s)), s)] = str(TODAY)
                print(url, len(found))
                time.sleep(2)
        b.close()
    cutoff = str(TODAY - dt.timedelta(days=180))
    seen = {t: {s: d for s, d in v.items() if d >= cutoff} for t, v in seen.items()}
    with open(FILE, "w", encoding="utf-8") as f:
        json.dump(seen, f, ensure_ascii=False, indent=1)
    if unread:
        print("Not read:", *unread, sep="\n  ")
    # A page that fails now and then is normal, so say so only when a venue had no readable page at all.
    lost = [tid for tid, urls in PAGES.items() if all(any(x.startswith(u + " (") for x in unread) for u in urls)]
    if not news and not lost:
        return
    out = ["@jinarang, the weekly check found new wording on these venues' websites. Does a venue note on the About tab need changing?", ""]
    for tid, items in news.items():
        out += [f"### {theaters[tid]['name']}", f"Note now: {theaters[tid].get('note') or '(none)'}", ""]
        for s, url in items:
            s = re.sub(r"[`<>\[\]]", "", s).replace("@", "@\u200b")
            out += [f"> {s}", f"> ([page]({url}))", ""]
    if lost:
        out += ["### Could not be read this week", ", ".join(theaters[t]["name"] for t in lost) + ". If this repeats, the page address in `scripts/venue_notes.py` may need updating.", ""]
    out += ["To change a note, edit `note` for that venue at the top of [showtimes.json](../blob/main/showtimes.json), or paste this into a chat with Claude. "
            "If nothing needs changing, close this issue. The same sentence is not reported again."]
    with open("issue.md", "w", encoding="utf-8") as f:
        f.write("\n".join(out))
    with open("issue-title.txt", "w", encoding="utf-8") as f:
        f.write("Venue news to check: " + ", ".join(theaters[t]["name"] for t in [*news, *lost]))


if __name__ == "__main__":
    main()
