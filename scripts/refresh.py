"""Read each venue's own website and update showtimes.json. Runs every day on GitHub (.github/workflows/refresh.yml).

Each venue has one small reader below that returns a list of (date, time, title, url, extras).
merge() then combines that with the stored listings:
- a film already listed keeps its title, year, notes and flags, so corrections made by hand in showtimes.json last;
- if a venue cannot be read, or suddenly shows far fewer films, its stored listings stay and its "checked" date
  does not move, which the About tab shows to visitors.
Only venues' own pages, and the ticket pages they link to, are read. One slow request at a time.
"""
import datetime as dt
import html
import json
import os
import re
import sys
import time
import traceback
import unicodedata
import urllib.parse
import urllib.robotparser
from zoneinfo import ZoneInfo

import requests

UA = "SeattleScreenings/1.0 (+https://jinarang.github.io/seattle-screenings/)"
TZ = ZoneInfo("America/Los_Angeles")
NOW = dt.datetime.now(TZ)
TODAY = NOW.date()
KEY = os.environ.get("TMDB_KEY", "").strip()
MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
SKIP = re.compile(r"rent the beacon|private (event|rental)|trivia$|moviecat|jam session|gift card|workshop|tourney|tournament|karaoke|bingo", re.I)
robots = {}


# ---------- reading pages ----------
def allowed(url):
    host = "https://" + urllib.parse.urlparse(url).netloc
    if host not in robots:
        rp = urllib.robotparser.RobotFileParser()
        try:
            r = requests.get(host + "/robots.txt", headers={"User-Agent": UA}, timeout=20)
            rp.parse(r.text.splitlines() if r.ok else [])
        except requests.RequestException:
            rp.parse([])
        robots[host] = rp
    return robots[host].can_fetch(UA, url)


def get(url):
    if not allowed(url):
        raise RuntimeError("robots.txt asks not to read " + url)
    time.sleep(1.5)
    r = requests.get(url, headers={"User-Agent": UA}, timeout=40)
    r.raise_for_status()
    r.encoding = "utf-8"
    return r.text


def text(h):
    h = re.sub(r"(?s)<(script|style|svg)\b.*?</\1>|<!--.*?-->", " ", h)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", h))).strip()


def norm(s):
    s = unicodedata.normalize("NFKD", html.unescape(s)).encode("ascii", "ignore").decode().lower().replace("&", " and ")
    return re.sub(r"[^a-z0-9]+", "", s)


def near(month, day):
    """The date with this month and day that is closest to now."""
    c = []
    for y in (TODAY.year - 1, TODAY.year, TODAY.year + 1):
        try:
            c.append(dt.date(y, month, day))
        except ValueError:
            pass
    return min(c, key=lambda d: abs((d - TODAY).days - 100))


def clock(s):
    """'7:30 PM' -> '19:30'. Midnight belongs to the evening before, so it is 24:00."""
    if re.search(r"midnight", s, re.I):
        return "24:00"
    m = re.search(r"(\d{1,2})(?:[:.](\d\d))?\s*([ap])\.?m", s, re.I)
    if not m:
        return None
    h = int(m[1]) % 12 + (12 if m[3].lower() == "p" else 0)
    return "24:00" if h == 0 and not int(m[2] or 0) else f"{h:02d}:{m[2] or '00'}"


SMALL = {"a", "an", "and", "at", "by", "for", "from", "in", "of", "on", "or", "the", "to", "with"}


def title_case(s):
    s = re.sub(r"\s+", " ", html.unescape(s)).strip().replace("'", "’")
    letters = [c for c in s if c.isalpha()]
    if not letters or sum(c.isupper() for c in letters) < 0.8 * len(letters) or len(letters) < 4:
        return s
    out = []
    for i, w in enumerate(s.split(" ")):
        lw = w.lower()
        if re.fullmatch(r"[ivx]+[:.,]?", lw) and lw not in ("i", "x"):
            out.append(w)
        elif lw in SMALL and i and not out[-1].endswith(":"):
            out.append(lw)
        else:
            out.append(re.sub(r"(^|[-(“\"/])(\w)", lambda m: m[1] + m[2].upper(), lw))
    return " ".join(out)


# ---------- the venues ----------
def beacon(old):
    h, out = get("https://thebeacon.film/calendar"), []
    for part in re.split(r"(?=<h2[^>]*month-heading)", h)[1:]:
        month = MONTHS[text(part[:part.index("</h2>")]).lower()[:3]]
        for cell in re.split(r'(?=<div class="cal-cell)', part)[1:]:
            d = re.search(r'class="cal-date"[^>]*>\s*(\d+)', cell)
            if not d:
                continue
            for e in re.split(r'(?=<div class="cal-entry)', cell)[1:]:
                a = re.search(r'(?s)<a href="([^"]+)" class="cal-movie[^>]*>(.*?)</a>', e)
                if a:
                    x = {"note": "Sold out"} if re.search(r"sold out", text(e), re.I) else {}
                    for t in re.findall(r'(?s)class="cal-time[^>]*>(.*?)</span>', e) or [""]:
                        out.append((near(month, int(d[1])), clock(text(t)), title_case(text(a[2])), "https://thebeacon.film" + a[1].split("?")[0], x))
    return out


def beacon_year(url):
    m = re.search(r'"datePublished":"(\d{4})', get(url))
    return m and int(m[1])


def nwff(old):
    out, start = [], TODAY - dt.timedelta(days=TODAY.weekday())
    for w in range(7):
        h = get(f"https://nwfilmforum.org/calendar/?start={start + dt.timedelta(weeks=w)}")
        for it in re.split(r'(?=<div class="calendar__item )', h)[1:]:
            if "calendar__item--film" not in it[:200]:
                continue
            s, a = re.search(r'itemprop="startDate" content="(\d{4}-\d\d-\d\d)T(\d\d:\d\d)', it), re.search(r'(?s)<a href="([^"]+)" class="calendar__item__link">(.*?)</a>', it)
            if s and a:
                out.append((dt.date.fromisoformat(s[1]), s[2], text(a[2]).replace("'", "’"), a[1], {}))
    return sorted(set((a, b, c, d) for a, b, c, d, _ in out)) and [(a, b, c, d, {}) for a, b, c, d in sorted(set((a, b, c, d) for a, b, c, d, _ in out))]


def nwff_year(url):
    m = re.search(r"\([^()]{3,90}, ((?:19|20)\d\d), \d+ min", text(get(url)))
    return m and int(m[1])


def siff(old):
    out, page = [], get("https://www.siff.net/cinema/in-theaters")
    days = {TODAY + dt.timedelta(days=i) for i in range(14)}
    stamp = re.compile(r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.? (\d{1,2}), (20\d\d)")
    for m, d, y in stamp.findall(text(page)):
        try:
            x = dt.date(int(y), MONTHS[m.lower()], int(d))
        except ValueError:
            continue
        if 0 <= (x - TODAY).days <= 90:
            days.add(x)
    for e in old:                       # special events found earlier: read their days again for times
        x = dt.date.fromisoformat(e["date"])
        if (x - TODAY).days <= 90:
            days.add(x)
    for day in sorted(days):
        h = get(f"https://www.siff.net/calendar?view=list&date={day}")
        for it in re.split(r'(?=<div class="item">)', h)[1:]:
            a = re.search(r'(?s)<h3>\s*<a href="([^"]+)"[^>]*>(.*?)</a>', it)
            if not a or not re.search(r'class="times"', it):
                continue
            url = urllib.parse.urljoin("https://www.siff.net", html.unescape(a[1]))
            meta = re.search(r'(?s)<p class="meta">(.*?)</p>', it)
            year = meta and re.search(r"\b(19|20)\d\d\b", text(meta[1]))
            for v in re.split(r'(?=<h3>\s*<a href="/cinema/cinema-venues)', it[it.index('class="times"'):])[1:]:
                place = text(v[:v.index("</h3>")])
                x = {"place": place, "run": "/in-theaters/" in url}
                if year and "stage-to-screen" not in url and "exhibition-on-screen" not in url:
                    x["year"] = int(year[0])
                times = [clock(t) for t in re.findall(r">\s*(\d{1,2}:\d\d [AP]M)\s*<", v)]
                for t in times or [None]:
                    out.append((day, t, re.sub(r"^Community Screening: (.+)$", r"\1 (community screening)", text(a[2]).replace("'", "’")), url, x))
    return out


def egyptian(old):
    out, seen = [], set()
    for p in ("https://www.wflmseattle.com/", "https://www.wflmseattle.com/coming-soon"):
        for fig in re.findall(r'(?s)<figure class="gallery-grid-item.*?</figure>', get(p)):
            a, cap = re.search(r'<a[^>]*href="(https://[^"]+/events/[^"]+)"', fig), text(re.sub(r"(?s)^.*?<figcaption", "<figcaption", fig))
            if not a or a[1] in seen:
                continue
            seen.add(a[1])
            url = html.unescape(a[1])
            d = re.search(r"\b(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)[A-Z]*\.? (\d{1,2})\b", cap)
            if d:
                times = [clock(t) for t in re.findall(r"\d{1,2}(?::\d\d)?\s*[AP]M|MIDNIGHT", cap)] or [None]
                for t in times:
                    out.append((near(MONTHS[d[1].lower()], int(d[2])), t, None, url, {}))
                continue
            kept = [e for e in old if e["url"] == url]
            for e in kept:              # "Saturdays in January": the dates were worked out before
                for t in e["times"] or [None]:
                    out.append((dt.date.fromisoformat(e["date"]), t, e["title"], url, {}))
            if not kept:                # a new series: its ticket page gives every date
                for m, dd, y, t in set(re.findall(r"\b([A-Z][a-z]{2}) (\d{1,2}), (20\d\d) at (\d{1,2}(?::\d\d)?[ap]m)", text(get(url)))):
                    if m.lower() in MONTHS:
                        out.append((dt.date(int(y), MONTHS[m.lower()], int(dd)), clock(t), None, url, {}))
    return out


def egyptian_title(url):
    """The poster has no text, so the ticket page's own heading gives the title."""
    try:
        h = get(url)
        m = re.search(r'"@type"\s*:\s*"Event",\s*"name"\s*:\s*"((?:[^"\\]|\\.)*)"', h)
        if m:
            return title_case(json.loads('"' + m[1] + '"'))
        m = re.search(r'property="og:title" content="([^"]+)"', h)
        if m:
            return title_case(re.split(r" \| | Tickets", html.unescape(m[1]))[0])
    except (requests.RequestException, RuntimeError):
        pass
    return title_case(re.sub(r"--?tickets$", "", url.rstrip("/").split("/")[-1], flags=re.I).replace("-", " ").upper())


def grand_illusion(old):
    home, out = get("https://grandillusioncinema.org/"), []
    links = {norm(text(t)): u for u, t in re.findall(r'(?s)<a class="film-title" href="([^"]+)">(.*?)</a>', home)}
    m = TODAY.replace(day=1)
    for _ in range(3):
        h = get(f"https://grandillusioncinema.org/calendar/?month={m:%Y-%m}")
        for day in re.split(r'(?=<li class="day)', h):
            d = re.search(r'date-display--day__full">\s*\w+, (\w+) (\d+), (\d{4})', day)
            for f in re.findall(r'(?s)<button class="film.*?</button>', day) if d else []:
                t = text(re.search(r'(?s)film-title">(.*?)</span>', f)[1])
                times = re.findall(r"\d{1,2}(?::\d\d)?\s*[ap]m", text(f[f.index("film-times"):]) if "film-times" in f else "")
                for x in times or [""]:
                    out.append((dt.date(int(d[3]), MONTHS[d[1].lower()[:3]], int(d[2])), clock(x), t.replace("'", "’"), links.get(norm(t), "https://grandillusioncinema.org/calendar/"), {}))
        m = (m + dt.timedelta(days=32)).replace(day=1)
    have = {(str(o[0]), norm(o[2])) for o in out}
    for e in old:                       # films announced on their own pages, not on the calendar yet
        if (e["date"], norm(e["title"])) not in have and e["url"] in home:
            for t in e["times"] or [None]:
                out.append((dt.date.fromisoformat(e["date"]), t, e["title"], e["url"], {}))
    return out


def quality_flea(old):
    h, out = get("https://qualityfleacenter.com/calendar") + get("https://qualityfleacenter.com/"), []
    urls = {u: text(b) for u, b in re.findall(r'(?s)<a[^>]*href="(/events/[^"]+)"[^>]*>(.*?)</a>', h) if re.search(r"·\s*Film\b", text(b))}
    for e in old:
        urls.setdefault(urllib.parse.urlparse(e["url"]).path, "")
    for u in urls:
        p = get("https://qualityfleacenter.com" + u)
        n, s = re.search(r'"@type":"Event","name":"((?:[^"\\]|\\.)*)"', p), re.search(r'"startDate":"([^"]+)"', p)
        if n and s:
            when = dt.datetime.fromisoformat(s[1]).astimezone(TZ)
            t = re.sub(r"(?i)^quality film club presents:?\s*", "", json.loads('"' + n[1] + '"'))
            out.append((when.date(), f"{when:%H:%M}", title_case(t), "https://qualityfleacenter.com" + u, {}))
    return out


FULL_DATE = re.compile(r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.? (\d{1,2}), (20\d\d)")


def clockout(old):
    links, names = {}, {}
    for u, t in re.findall(r'<a\s+title="([^"]*)"[^>]*?\shref="([^"]+)"', get("https://clockoutlounge.com/tm-attraction/tuesdays-with-kev/")):
        d = FULL_DATE.search(u)
        if d and "/tm-event/" in t:
            date = dt.date(int(d[3]), MONTHS[d[1].lower()[:3]], int(d[2]))
            links[date], names[date] = t, re.sub(r" - (Mon|Tue|Wed|Thu|Fri|Sat|Sun) - .*$", "", html.unescape(u))
    out = []

    def add(date, n, body, url):
        x = {"note": "Free, 21+"} if re.search(r"free|kev", n, re.I) else {"note": "21+"}
        y = re.search(r"\((\d{4})\)", n)
        if y:
            x["year"] = int(y[1])
        n = re.sub(r"(?i)^(tuesdays with kev\s*[-–:]*|kev['’]s (?:free )?movie night!?\s*(feat\.?|[-–:])?)\s*|\s*\([^)]*\)\s*$", "", n).strip()
        s = re.search(r"Show:\s*(\d\d?:\d\d [ap]m)", body)
        out.append((date, clock(s[1]) if s else None, title_case(n), url, x))
    for ev in re.split(r'(?=<div class="tw-name event-title">)', get("https://clockoutlounge.com/tm_genre/film-film/"))[1:]:
        n = text(ev[:ev.index("</div>")])
        d = FULL_DATE.search(text(ev[:3000]))
        if not d:
            continue
        date = dt.date(int(d[3]), MONTHS[d[1].lower()[:3]], int(d[2]))
        add(date, n, text(ev[:3000]), links.get(date, "https://clockoutlounge.com/tm_genre/film-film/"))
    for date in links:
        if date >= TODAY and date not in {o[0] for o in out}:
            if SKIP.search(names[date]):
                continue
            try:
                body = text(get(links[date]))
            except requests.RequestException:
                body = ""               # list it without a time rather than lose the whole venue
            add(date, names[date], body, links[date])
    return out


# These three build their pages in the browser, so a real (headless) one opens the page and we read the data it loads.
def browser(url, want, wait=9000):
    from playwright.sync_api import sync_playwright
    if not allowed(url):
        raise RuntimeError("robots.txt asks not to read " + url)
    p = sync_playwright().start()
    b = p.chromium.launch()
    g = b.new_context(user_agent=UA, timezone_id="America/Los_Angeles", viewport={"width": 1280, "height": 2500}).new_page()
    seen = []

    def on(r):
        if "json" in r.headers.get("content-type", "") and want in r.url:
            try:
                seen.append((r.url, r.request.post_data or "", dict(r.request.headers), r.json()))
            except Exception:
                pass
    g.on("response", on)
    g.goto(url, timeout=60000)
    g.wait_for_timeout(wait)
    return p, b, g, seen


def indy(url, base, old):
    """Central Cinema and Tasveer use the same ticketing system: ask it for each date, as their own pages do."""
    p, b, g, seen = browser(url, "/graphql")
    try:
        if not any("showingsForDate" in s[1] for s in seen):    # the calendar page does not ask for times; a film page does
            g.goto(urllib.parse.urljoin(url, g.locator('a[href*="/movie/"]').first.get_attribute("href")), timeout=60000)
            g.wait_for_timeout(9000)
        ask = {k: next(s for s in reversed(seen) if k + "(" in s[1]) for k in ("datesWithShowing", "showingsForDate")}
        keep = ("circuit-id", "client-type", "site-id", "content-type", "is-electron-mode", "accept")

        def call(k, **v):
            body = json.loads(ask[k][1])
            body["variables"].update(movieId=None, titleClassIds=[], siteIds=[int(ask[k][2]["site-id"])], **v)
            g.wait_for_timeout(1000)
            r = g.evaluate("([h,b])=>fetch('/graphql',{method:'POST',headers:h,body:b}).then(r=>r.json())",
                           [{a: c for a, c in ask[k][2].items() if a in keep}, json.dumps(body)])
            return r["data"][k]
        out = []
        for day in json.loads(call("datesWithShowing")["value"]):
            if (dt.date.fromisoformat(day) - TODAY).days > 60:
                break
            for s in call("showingsForDate", date=day)["data"]:
                m = s["movie"]
                if s["private"] or not s["published"] or SKIP.search(m["name"]):
                    continue
                when = dt.datetime.fromisoformat(s["time"].replace("Z", "+00:00")).astimezone(TZ)
                t, x = f"{when:%H:%M}", {}
                date = when.date()
                if t < "03:00":
                    date, t = date - dt.timedelta(days=1), f"{24 + when.hour}:{when:%M}"
                if m.get("tmdbId") and m.get("releaseDate"):
                    x = {"year": int(m["releaseDate"][:4]), "run": True}
                n = re.sub(r"\s*\((19|20)\d\d,[^)]*\)\s*$", "", m["name"])
                out.append((date, t, title_case(n), f"{base}/movie/{m['urlSlug']}/", x))
        return out
    finally:
        b.close()
        p.stop()


def central(old):
    return [(a, b, c, d, {k: v for k, v in x.items() if k != "run"}) for a, b, c, d, x in indy("https://central-cinema.com/calendar/", "https://central-cinema.com", old)]


def tasveer(old):
    return indy("https://filmcenter.tasveer.org/showtimes/", "https://filmcenter.tasveer.org", old)


def majestic(old):
    url = "https://www.majesticbay.com/special-screenings/"
    p, b, g, seen = browser(url, "majesticbay.com")
    try:
        page = g.content()
    finally:
        b.close()
        p.stop()
    names = {}
    for u, _, _, j in seen:
        for n in ((j.get("data") or {}).get("allMovie") or {}).get("nodes", []) if isinstance(j, dict) else []:
            names[n["id"]] = n["title"]
    out = []
    for u, _, _, j in seen:
        if "/schedule?" not in u or "SpecialEvent" not in u:
            continue
        for mid, days in j["X05TV"]["schedule"].items():
            card = re.search(rf'(?s)<h3[^>]*><a[^>]*href="/movies/{mid}-[^"]*"[^>]*>([^<]+)</a></h3>(.*?)(?=<h3|$)', page)
            name = html.unescape(card[1]) if card else names.get(mid)
            if not name:
                continue
            x, y = {}, re.search(r"\s*\((\d{4})\)$", name)
            if y:
                name, x["year"] = name[:y.start()], int(y[1])
            if card and "Retro Night" in card[2]:
                x["note"] = "Retro Night"
            for shows in days.values():
                for s in shows:
                    out.append((dt.date.fromisoformat(s["startsAt"][:10]), s["startsAt"][11:16], title_case(name), url, x))
        break
    else:
        raise RuntimeError("the special screenings did not load")
    have = {norm(o[2]) for o in out}
    for e in old:                       # announced in the page's text, tickets not on sale yet
        if norm(e["title"]) not in have and norm(e["title"]) in norm(text(page)):
            out += [(dt.date.fromisoformat(e["date"]), t, e["title"], e["url"], {}) for t in e["times"] or [None]]
    return out


VENUES = {"eg": egyptian, "be": beacon, "ce": central, "si": siff, "nw": nwff, "gi": grand_illusion,
          "ta": tasveer, "mb": majestic, "co": clockout, "qf": quality_flea}
MAY_BE_EMPTY = {"co", "qf", "gi"}


# ---------- filling in what a listing does not say ----------
def certain_year(title):
    """Only for a title that clearly means one famous film; otherwise no year, because a wrong one links to the wrong film."""
    if not KEY:
        return None
    try:
        h, q = {"User-Agent": UA}, {"query": title}
        if len(KEY) > 60:
            h["Authorization"] = "Bearer " + KEY
        else:
            q["api_key"] = KEY
        r = requests.get("https://api.themoviedb.org/3/search/movie", params=q, headers=h, timeout=30).json()["results"]
    except Exception:                   # say nothing: the error text could hold the key
        return None
    r = sorted((x for x in r if norm(x["title"]) == norm(title) and x.get("release_date")), key=lambda x: -x["vote_count"])
    if r and r[0]["vote_count"] >= 400 and (len(r) == 1 or r[0]["vote_count"] >= 8 * r[1]["vote_count"]):
        return int(r[0]["release_date"][:4])


SERIES = re.compile(r"^(Hecklevision|Seattle Scare Society|Cinemancy|SIFF Movie Club|SIFF Book Club|Truth to Fiction|WTF with STUFF|Mourning Sickness Vol\. \d+): (.+)$")
EXTRA = re.compile(r"\s*(\((?:[^)]*(?:restoration|4k|2k|70mm|35mm|16mm|cut|community screening|anniversary|sing-?along)[^)]*)\)|[-–:]? ?(?:new )?4K restoration|: \d+th anniversary.*|,? new year.s eve sing-?along| sing-?along)\s*$", re.I)


def plain(title):
    m = SERIES.match(title)
    t = m[2] if m else title
    while EXTRA.search(t):
        t = EXTRA.sub("", t)
    return t.strip()


def merge(tid, rows, stored):
    today = str(TODAY)
    past = [e for e in stored if e["date"] < today]
    future = [e for e in stored if e["date"] >= today]
    by_url, by_title = {}, {}
    for e in stored:                    # later entries win
        by_title[norm(e["title"])] = e
        by_url.setdefault(e["url"], {})[e["title"]] = e

    def known(title, url):
        if title and norm(title) in by_title:
            return by_title[norm(title)]
        same = by_url.get(url, {})
        return next(iter(same.values())) if len(same) == 1 and tid != "mb" else None

    groups, asked = {}, {}
    for date, t, title, url, x in rows:
        if str(date) < today or title and SKIP.search(title):
            continue
        k = known(title, url)
        if not k and title is None:
            title = asked[url] = asked.get(url) or egyptian_title(url)
            k = known(title, url)
        name = k["title"] if k else title
        g = groups.setdefault((str(date), name, x.get("place")), {"times": set(), "url": url, "x": x, "k": k})
        if t:
            g["times"].add(t)
        if x.get("note") and not g["x"].get("note"):
            g["x"] = {**g["x"], "note": x["note"]}
    days = {}
    for date, name, place in groups:
        days.setdefault(name, set()).add(date)

    out, years = [], {}
    for (date, name, place), g in groups.items():
        k, x = g["k"] or {}, g["x"]
        same_day = next((e for e in future if e["date"] == date and e["title"] == name and e.get("place") == place), {})
        e = {"date": date, "theater": tid, "title": name, "times": sorted(g["times"]) or same_day.get("times", []), "url": k["url"] if k and g["url"].endswith("/tm_genre/film-film/") else g["url"], "added": k.get("added", today)}
        if k:
            for f in ("film", "year", "new", "also"):
                if f in k:
                    e[f] = k[f]
            note = same_day.get("note") or k.get("note")
            if note and not (note == "Sold out" and x.get("note") != "Sold out"):
                e["note"] = note
        elif plain(name) != name:
            e["film"] = plain(name)
        if x.get("note") == "Sold out" or "note" not in e and x.get("note"):
            e["note"] = x["note"]
        if place:
            e["place"] = place
        if "year" not in e and not k:
            if name not in years:
                years[name] = x.get("year") or {"be": beacon_year, "nw": nwff_year}.get(tid, lambda u: None)(g["url"]) or (certain_year(plain(name)) if tid in ("eg", "co", "qf") else None)
            if years[name]:
                e["year"] = years[name]
        if not k and x.get("run") and len(days[name]) >= 3 and e.get("year", 0) >= TODAY.year - 1:
            e["new"] = True
        if same_day.get("opens") and days[name] == {date}:
            e["opens"] = True
        out.append(e)

    # Venues take a showing off their pages once it starts. Keep today's, so that late buyers still find it.
    begun = f"{NOW:%H:%M}"
    for old in (e for e in future if e["date"] == today):
        times = [t for t in old["times"] if t <= begun]
        now = next((e for e in out if e["date"] == today and e["title"] == old["title"] and e.get("place") == old.get("place")), None)
        if now:
            now["times"] = sorted({*now["times"], *times})
        elif times:
            out.append({**old, "times": times})

    # Beyond the last day this venue's pages reach, keep what was found before.
    last = max((e["date"] for e in out), default=today)
    if tid in ("si", "eg", "ta", "ce"):
        seen = {(e["date"], norm(e["title"])) for e in out}
        out += [e for e in future if not e["times"] and (e["date"], norm(e["title"])) not in seen and (tid == "si" or e["date"] > last)]
    out += [e for e in future if e["date"] > last and e not in out and tid not in ("co", "qf")]
    if len(future) >= 3 and len(out) < len(future) / 2 or not out and future and tid not in MAY_BE_EMPTY:
        raise RuntimeError(f"only {len(out)} screenings found where {len(future)} were listed")
    oldest = str(TODAY - dt.timedelta(days=45))
    return [e for e in past if e["date"] >= oldest] + out


def current_note(note, today=None):
    """Drop a sentence such as "On winter break until January 4." once that day has come."""
    today, keep = today or TODAY, []
    for part in re.split(r"(?<=\.)\s+", note):
        m = re.search(r"\b(until|through) ([A-Z][a-z]+)\.? (\d{1,2})\b(?:, (\d{4}))?", part)
        if m and m[2].lower()[:3] in MONTHS:
            mon, day = MONTHS[m[2].lower()[:3]], int(m[3])
            end = min((dt.date(y, mon, day) for y in ([int(m[4])] if m[4] else range(today.year - 1, today.year + 2))), key=lambda d: abs((d - today).days))
            if today > end or m[1] == "until" and today == end:
                continue
        keep.append(part)
    return " ".join(keep)


def check(d):
    for e in d["screenings"]:
        dt.date.fromisoformat(e["date"])
        assert e["theater"] in d["theaters"] and e["title"] and e["url"].startswith("https://"), e
        assert all(re.fullmatch(r"[0-2]\d:[0-5]\d", t) for t in e["times"]), e
        assert isinstance(e.get("year", 0), int), e


def write(d, path):
    head = {k: v for k, v in d.items() if k not in ("theaters", "screenings")}
    j = lambda x: json.dumps(x, ensure_ascii=False, separators=(",", ":"))
    with open(path, "w", encoding="utf-8") as f:
        f.write(j(head)[:-1] + ',"theaters":{\n' + ",\n".join(f"{j(k)}:{j(v)}" for k, v in d["theaters"].items()) + '\n},"screenings":[\n' + ",\n".join(j(e) for e in d["screenings"]) + "\n]}\n")


def main():
    with open("showtimes.json", encoding="utf-8") as f:
        d = json.load(f)
    failed, report = [], {}
    for tid, read in VENUES.items():
        stored = [e for e in d["screenings"] if e["theater"] == tid]
        try:
            rows = read([e for e in stored if e["date"] >= str(TODAY)])
            new = merge(tid, rows, stored)
            check({**d, "screenings": new})
        except Exception as err:
            failed.append(tid)
            report[tid] = f"{type(err).__name__}: {str(err)[:200]}"
            print(f"{tid}: not updated, kept {len(stored)} stored. {type(err).__name__}: {str(err)[:300]}")
            traceback.print_exc(limit=3)
            continue
        d["screenings"] = [e for e in d["screenings"] if e["theater"] != tid] + new
        d["theaters"][tid]["checked"] = str(TODAY)
        print(f"{tid}: {len(new)} screenings, was {len(stored)}")
    if len(failed) == len(VENUES):
        sys.exit("No venue could be read")
    for t in d["theaters"].values():
        t["note"] = current_note(t.get("note") or "")
    d["screenings"].sort(key=lambda e: (e["date"], e["theater"], (e["times"] or ["99"])[0], e["title"]))
    d["updated"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    check(d)
    write(d, "showtimes.json")
    # What went wrong, if anything, for whoever fixes it: the logs on GitHub can only be read when signed in.
    with open("scripts/refresh_last.json", "w", encoding="utf-8") as f:
        json.dump({"run": d["updated"], "not_read": report}, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
