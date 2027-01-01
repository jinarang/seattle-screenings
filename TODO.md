# To do

Future fixes and features for Seattle Screenings. Tick an item when it is done, and add new ones under the heading that fits.

## Setup

- [x] Add a free TMDB key so posters appear (Settings > Secrets and variables > Actions > New repository secret, named `TMDB_KEY`).
- [x] Turn on GitHub Pages (Settings > Pages > Deploy from a branch > `main`, `/ (root)`) and check that the live site loads.
- [ ] Confirm that the first overnight refresh worked: a commit called "Update listings 2026-12-29", and that date on the site.

## Fixes and safeguards

- [ ] **Check links before saving.** A script with a list of approved websites that fails if a listing links anywhere else. Prompted by *Lost in Translation* linking to a news article instead of the venue.
- [ ] **Check links on the page.** `index.html` compares each link with the same list, and falls back to the venue's own calendar if the link is not approved.

- [ ] **Film matching.** Links and posters are looked up by title and year. Listings without a year get none; check now and then for wrong or missing matches in `films.json`.

## Listings gaps

- [ ] Central Cinema: most dates after January 2 have no showtimes yet. The daily refresh should fill in the next 10 days on each run; check that it does.
- [ ] Tasveer: only posts showtimes a few days ahead.
- [ ] Admiral Theater (West Seattle): not covered, because its site was behind a human-verification check. Decide whether to include it.
- [ ] **Major chains.** Theaters like AMC and Regal may also have repertory screenings (classics, anniversary re-releases, one-off events). Add those to the site, leaving out the chains' regular new releases. First step: check which Seattle locations show them, and whether the chains' own websites can be read by the daily refresh.

## Ideas

- [ ] **Add to calendar.** Removed for now, because one link per film did not say which showing it meant. Suggestion: make each showtime its own button, so clicking "7 pm" adds that showing.
- [ ] **Monthly venue check.** Look for new, closed or moved venues and film forums, and send a list to approve. It should not change the site by itself.
- [ ] **Social media.** Decide whether to track venues' own accounts. Instagram often blocks automated reading.
- [ ] **Custom web address** in place of the github.io one.
- [ ] **Use the telephone pole poster wall.** Large posters as tilted flyers, kept as a mockup with made-up posters in `design/telephone-pole.html`. Kept for later.

- [ ] **Clearer title.** Some people cannot tell what the site is for. Options so far: keep "Seattle Screenings" and add a line such as "Classic, cult and indie films in Seattle theaters"; "Indie & Repertory Screenings around Seattle"; "Seattle Indie* Screenings"; "Seattle Rep* Screenings" (clashes with the Seattle Rep theater company). On hold.
- [ ] **Mark the exceptions.** Films with more dates could say "Also Fri, Sat" in the small text under the title.

## Decisions so far

- When a film plays at several venues on the same day, its rows are kept together, one per venue. Films are in order of their first showing that day.
- Today's films stay listed all day, since previews run long and people buy tickets late. A showtime is dimmed an hour after it starts, and the page moves on to the next day at 1 am.
- Venue notes are checked every Monday (`.github/workflows/venue-notes.yml`, script `scripts/venue_notes.py`). With the `ANTHROPIC_API_KEY` secret, Claude Sonnet reads the venues' pages and may change a note only if it quotes a sentence that is on the page; each change is a commit with that sentence. Without the secret, new wording is reported as an issue.
- The venues have their own tab. "About" sits under the title in the banner and opens a small box right under it.
- The daily refresh runs on GitHub (`.github/workflows/refresh.yml`, script `scripts/refresh.py`), with one small reader per venue. If a venue redesigns its website, its reader needs fixing; until then its stored listings stay, its "Last read" date stops moving, and after 3 days GitHub emails the repository's owner. Titles, years and notes corrected by hand in `showtimes.json` are kept.
- Listings come only from venues' and organizers' own websites and the ticket pages they link to. No news sites or event guides.
- A film's link goes to the venue's page for that film, then its ticket page, then the venue's calendar.
- The daily refresh changes only `showtimes.json`. Do not edit that file by hand, because the next run overwrites it.
- The design is our own, with two dark themes and no light mode. The palette button at the top right steps through them and the choice is remembered on that device. **Art Deco** is black and gold, with the Space Needle, a ferry and Mount Rainier in a stepped frame, and ticket-shaped showtimes. **Night ferry** (the default) is the blue moonlit banner with tear-off tabs. To add a theme, copy a theme block in `index.html` and add its name to `THEMES`.
- Rows stay compact: title with year, IMDb and RT on the left, venue in the middle, times on the right, on phones too. There is no "one night only" tab or marker: about two thirds of the films play a single date, so it did not help anyone choose. Heavy display lettering is for the title and headings only. It should not borrow the look of pdxmovietimes.com, which inspired the idea of one page for a whole city's screenings.
- `films.json` is written by `scripts/film_links.py`, which GitHub runs whenever the listings change.
