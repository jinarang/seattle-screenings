# To do

Future fixes and features for Seattle Screenings. Tick an item when it is done, and add new ones under the heading that fits.

## Setup

- [ ] Turn on GitHub Pages (Settings > Pages > Deploy from a branch > `main`, `/ (root)`) and check that the live site loads.
- [ ] Confirm that the first overnight refresh worked: a commit called "Update listings 2026-12-29", and that date on the site.

## Fixes and safeguards

- [ ] **Check links before saving.** A script with a list of approved websites that fails if a listing links anywhere else. Prompted by *Lost in Translation* linking to a news article instead of the venue.
- [ ] **Check links on the page.** `index.html` compares each link with the same list, and falls back to the venue's own calendar if the link is not approved.

## Listings gaps

- [ ] Central Cinema: most dates after January 2 have no showtimes yet. The daily refresh should fill in the next 10 days on each run; check that it does.
- [ ] Tasveer: only posts showtimes a few days ahead.
- [ ] Admiral Theater (West Seattle): not covered, because its site was behind a human-verification check. Decide whether to include it.

## Ideas

- [ ] **Monthly venue check.** Look for new, closed or moved venues and film forums, and send a list to approve. It should not change the site by itself.
- [ ] **Social media.** Decide whether to track venues' own accounts. Instagram often blocks automated reading.
- [ ] **Custom web address** in place of the github.io one.

## Decisions so far

- Listings come only from venues' and organizers' own websites and the ticket pages they link to. No news sites or event guides.
- A film's link goes to the venue's page for that film, then its ticket page, then the venue's calendar.
- The daily refresh changes only `showtimes.json`. Do not edit that file by hand, because the next run overwrites it.
