# Vidiprinter+ website

The website for the Vidiprinter+ app for iPhone, iPad and Mac, served by GitHub Pages from `docs/index.html`.

Live at https://vidiprinterplus.app (GitHub Pages; the domain is set in `docs/CNAME` and its DNS is at Cloudflare).

Run the commands below from this folder (`cd ~/Developer/VidiprinterWebsite`).

| File | What's in it |
|---|---|
| `content.json` | Every word on the page: header, title, tabs, the features, the download button and the footer. Also the App Store link and the typing speeds |
| `highlights.json` | The feed's six rows, written by `top` (or `pick`) each weekend |
| `shortlist.json` | The weekend's top 10, written by `pick`. Not published |
| `template.html` | The home page's layout |
| `privacy.html` | The privacy policy's text, as HTML |
| `style.css`, `page-template.html` | The shared styling, and the layout of every page but the home page |
| `pages/` | The words of the "What is a vidiprinter?" page. The competitions and FAQ pages come from `coverage` and `faq` in `content.json` |
| `images/og-image.jpg` | The picture in link previews (1200 × 630), made from three framed App Store screenshots |
| `docs/` | The built site: the pages, `style.css`, `robots.txt`, `sitemap.xml` and `llms.txt`. Don't edit these: the next build replaces them |
| `site.py` | Lists the weekend's top 10, writes your six, builds the page and publishes it |

## Each weekend (Sunday evening or Monday)

```bash
python3 site.py pick
```

This reads Friday to today and lists the weekend's top 10 rows, strongest first, each led by a different type of stat. Under each row is its stat line, and sometimes a second line marked `+`, which appears only if no other row on the page has that type. Then it asks for your six:

```
Your 6, in order, top of the page first (e.g. 3 1 7 2 9 5):
```

The first number you give sits at the top of the page. The feed prints from the bottom up, so that row types last. Your choice is written to `highlights.json` and the page is rebuilt. Check `docs/index.html` in a browser, then put it live:

```bash
python3 site.py publish
```

To change your mind, run `top` with new numbers. It reuses the same top 10 and doesn't fetch the feed again:

```bash
python3 site.py top 2 5 1 8 3 9
```

`top` with no numbers shows the list again and asks. `pick --dry-run` shows the top 10 without writing anything. `--goals` and `--fulltimes` change the mix of the 10 (7 and 3 by default). `--weekend 2026-10-31` picks an earlier weekend; give its Saturday. You can still edit `highlights.json` by hand, then run `publish`.

`pick` reads the production feed with a session token. It finds the token in `$VIDI_TOKEN`, then `~/.config/vidiprinter/token`, then Commentator Pro's saved one. If the server refuses it, refresh the token and run `pick` again.

## Changing the words

Edit `content.json`, then run this:

```bash
python3 site.py build
```

Check `docs/index.html` in a browser, then run `publish`.

- `~~words~~` strikes words through.
- The colours are yellow, cyan, green, red, magenta and grey.
- `typing` sets how fast the feed and the features type out, in characters a second. The app types at 36.
- `{dates}` in `feedNote` becomes the weekend's dates.
- A stray comma before a closing `]` or `}` is fine. For any other mistake, the build names the line.
- Write a double quote inside text as `\"`. Apostrophes are fine as they are.
- When the app is live, put its link in `appStoreUrl`. The header then says GET THE APP and the main button becomes Apple's official "Download on the App Store" badge (`app-store-badge.svg`, from Apple's marketing pack, used as it comes). Don't redraw the badge or use the Apple logo on its own.

## The privacy policy

It's at https://vidiprinterplus.app/privacy.html. Edit `privacy.html`, update the date at the top, then run `build` and `publish`. The app and App Store Connect link to this address.

## Search engines and AI assistants

`build` gives every page its own title, description, canonical address, link-preview tags, Apple's Smart App Banner and schema.org structured data (the app, the company and, on the FAQ, every question). It also writes:

- `docs/robots.txt`: every crawler allowed, AI assistants included, with the sitemap's address.
- `docs/sitemap.xml`: every page.
- `docs/llms.txt`: a plain summary of the app for AI assistants.

The facts they use (prices, the App Store id, the company) are under `site` in `content.json`. The pages are listed under `pages`; each is built to `docs/<slug>/index.html` and linked from every footer.

**Coverage changes** go in `coverage` in `content.json`, in step with the server's `LeagueCatalog.swift`, the app and `Vidiprinter/AppStore/listing.md`.
