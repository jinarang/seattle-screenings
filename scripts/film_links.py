"""Look up IMDb and Rotten Tomatoes links, and posters, for the films in showtimes.json.

Writes films.json, keyed by the listing's title. Links come from Wikidata, which needs no key.
Posters come from TMDB and are added only if the TMDB_KEY environment variable is set.

A film is looked up only if its listing has a "year". Without one, a common title could
match the wrong film, and no link is better than a wrong link.
"""
import datetime as dt
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

WD = "https://www.wikidata.org/w/api.php"
UA = "SeattleScreenings/1.0 (https://github.com/jinarang/seattle-screenings)"
KEY = os.environ.get("TMDB_KEY", "").strip()
RETRY_DAYS = 7
today = dt.date.today()


def get(url, params, headers=None):
    req = urllib.request.Request(url + "?" + urllib.parse.urlencode(params), headers={"User-Agent": UA, **(headers or {})})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503) or attempt == 3:
                raise
            time.sleep(5 * (attempt + 1))


def norm(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower().replace("&", " and ")
    return re.sub(r"[^a-z0-9]+", "", s)


def values(entity, prop):
    return [c["mainsnak"]["datavalue"]["value"] for c in entity.get("claims", {}).get(prop, [])
            if c["rank"] != "deprecated" and "datavalue" in c["mainsnak"]]


def wikidata(film, year):
    for extra in ("haswbstatement:P31=Q11424", "haswbstatement:P345"):
        hits = get(WD, dict(action="query", list="search", srsearch=f"{film} {extra}", srlimit=30, format="json"))
        ids = [h["title"] for h in hits["query"]["search"]]
        if not ids:
            continue
        ents = get(WD, dict(action="wbgetentities", ids="|".join(ids), props="labels|aliases|claims", format="json"))["entities"]
        found = []
        for i in ids:
            e = ents[i]
            names = {norm(v["value"]) for v in e.get("labels", {}).values()}
            names |= {norm(a["value"]) for al in e.get("aliases", {}).values() for a in al}
            years = {int(v["time"][1:5]) for v in values(e, "P577")}
            imdb = [v for v in values(e, "P345") if re.fullmatch(r"tt\d+", v)]
            if norm(film) in names and imdb and years and abs(min(years) - year) <= 1:
                rt = [v for v in values(e, "P1258") if re.fullmatch(r"m/[\w-]+", v)]
                found.append((min(years) != year, {"imdb": imdb[0], **({"rt": rt[0]} if rt else {})}))
        found.sort(key=lambda x: x[0])
        # two different films with the same title and an equally good year: leave it alone
        if found and (len(found) == 1 or found[0][0] != found[1][0]):
            return found[0][1]
    return {}


def poster(imdb):
    bearer = KEY.startswith("eyJ")
    r = get(f"https://api.themoviedb.org/3/find/{imdb}",
            {"external_source": "imdb_id", **({} if bearer else {"api_key": KEY})},
            {"Authorization": f"Bearer {KEY}"} if bearer else {})
    path = next((m["poster_path"] for m in r.get("movie_results", []) if m.get("poster_path")), None)
    return f"https://image.tmdb.org/t/p/w185{path}" if path else None


def main():
    shows = json.load(open("showtimes.json", encoding="utf-8"))["screenings"]
    old = json.load(open("films.json", encoding="utf-8")) if os.path.exists("films.json") else {}
    wanted = {}
    for e in shows:
        if e.get("year"):
            wanted.setdefault(e["title"], (e.get("film") or e["title"], e["year"]))
    out, errors = {}, 0
    print("TMDB key:", "found" if KEY else "missing, so no posters")
    for title, (film, year) in sorted(wanted.items()):
        x = old.get(title, {})
        if x.get("film") != film or x.get("year") != year:
            x = {"film": film, "year": year}
        stale = "checked" not in x or (today - dt.date.fromisoformat(x["checked"])).days >= RETRY_DAYS
        try:
            if "imdb" not in x and stale:
                x.update(wikidata(film, year))
                x["checked"] = today.isoformat()
                time.sleep(0.5)
            if KEY and "imdb" in x and "poster" not in x:
                x["poster"] = poster(x["imdb"])
                time.sleep(0.1)
        except (OSError, ValueError, KeyError) as err:
            errors += 1
            print(f"skipped {title}: {type(err).__name__} {getattr(err, 'code', '')}", file=sys.stderr)
        out[title] = x
    with open("films.json", "w", encoding="utf-8") as f:
        f.write("{\n" + ",\n".join(json.dumps(k, ensure_ascii=False) + ": " + json.dumps(v, ensure_ascii=False) for k, v in out.items()) + "\n}\n")
    print(f"{len(out)} films, {sum('imdb' in v for v in out.values())} with IMDb, {sum('rt' in v for v in out.values())} with Rotten Tomatoes, "
          f"{sum(bool(v.get('poster')) for v in out.values())} with posters, {errors} errors")
    print("no match:", ", ".join(k for k, v in out.items() if "imdb" not in v) or "none")


if __name__ == "__main__":
    main()
