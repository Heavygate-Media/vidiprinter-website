#!/usr/bin/env python3
"""The Vidiprinter+ website: build it, and refresh its feed from the weekend.

    python3 site.py pick [--weekend 2026-10-31] [--goals 7] [--fulltimes 3] [--dry-run]
    python3 site.py top [3 1 7 2 9 5]
    python3 site.py build
    python3 site.py publish

pick   reads the production feed for a weekend (Friday to Monday, up to today;
       --weekend is its Saturday, the latest one by default) and writes its
       top 10 rows, strongest first, to shortlist.json: goals with a stat
       line, then full times, each led by a different type of stat (similar
       rules count as one), at most two goals from one league and one row
       from a match, with a nudge for the Premier League, the Champions
       League and the Europa League. Lines the app no longer shows, and lines
       too long for a phone, are left out. A goal later ruled out is never
       picked. Then it asks for your six, in order. --dry-run prints the
       shortlist without writing anything.
top    writes the shortlist rows you name to highlights.json, top of the page
       first, adds a strong second line where its type isn't already on the
       page, then builds. With no numbers it shows the shortlist and asks.
build  makes docs/index.html from template.html, content.json (every word on
       the page) and highlights.json (the feed's rows); docs/privacy.html and
       the pages in content.json from page-template.html, privacy.html and
       pages/; and robots.txt, sitemap.xml and llms.txt. Run it after editing
       any of them by hand, then publish.

publish builds, commits the page and its sources, and pushes; GitHub Pages
       serves the new page a minute or two later.

Read-only against the server. The token comes from $VIDI_TOKEN, else
~/.config/vidiprinter/token, else Commentator Pro's saved one.
"""
import argparse, datetime as dt, hashlib, html, json, os, plistlib, re, subprocess, sys
import shutil
import urllib.error, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = HERE
CONTENT = os.path.join(HERE, "content.json")
HIGHLIGHTS = os.path.join(HERE, "highlights.json")
SHORTLIST = os.path.join(HERE, "shortlist.json")     # pick's top 10; not published
TEMPLATE = os.path.join(HERE, "template.html")
DOCS = os.path.join(HERE, "docs")                 # GitHub Pages serves docs/
OUT = os.path.join(DOCS, "index.html")
STYLE = os.path.join(HERE, "style.css")
# Apple's own "Download on the App Store" badge (black, US-UK English), used
# unaltered as Apple's marketing guidelines require. Never redraw it or use
# the Apple logo on its own.
BADGE = os.path.join(HERE, "app-store-badge.svg")
PRIVACY = os.path.join(HERE, "privacy.html")
PAGE_TEMPLATE = os.path.join(HERE, "page-template.html")   # the privacy policy and the pages in content.json
PAGES = os.path.join(HERE, "pages")                         # the explainer's text
IMAGES = os.path.join(HERE, "images")                       # the link-preview image
PRIVACY_OUT = os.path.join(DOCS, "privacy.html")
FAVICON = ("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E%3Crect width='64' "
           "height='64' rx='12' fill='%23000'/%3E%3Ctext x='32' y='44' font-family='Menlo,monospace' font-weight='700' "
           "font-size='30' text-anchor='middle' fill='%23ffeb33'%3EV+%3C/text%3E%3C/svg%3E")
# Crawlers named in robots.txt, all allowed: search engines and AI assistants.
CRAWLERS = ("Googlebot", "Bingbot", "Applebot", "Applebot-Extended", "Google-Extended", "GPTBot", "OAI-SearchBot",
            "ChatGPT-User", "ClaudeBot", "Claude-SearchBot", "Claude-User", "PerplexityBot", "Perplexity-User",
            "CCBot", "DuckAssistBot", "Meta-ExternalAgent", "Amazonbot")

COLOURS = {"yellow", "cyan", "green", "red", "magenta", "grey"}

# MARK: choosing

# Lines the app dropped (22 Oct rules doc), as in Tools/saturday.py.
GONE = {"late_equaliser", "late_lead", "club_milestone"}
LONGEST_LINE = 100           # characters; longer lines wrap badly on a phone
LINES_PER_ROW = 2
SECOND_LINE_MIN = 65     # a second line only when it is a strong one
# A nudge (added to a line's priority) for the names most visitors know.
FAVOURED = {8: 8, 2: 8, 5: 5, 501: 3, 9: 2}   # PL, UCL, UEL, SPL, Championship
PER_LEAGUE_GOALS = 2
TOP = 6                      # rows on the page


class Server:
    """Read-only calls to the production server, as the app makes them.
    The session token comes from $VIDI_TOKEN, else ~/.config/vidiprinter/token,
    else Commentator Pro's saved token. It is never printed or written down."""
    BASE = "https://commentator-pro-server.onrender.com"
    # The app's launch leagues: England, Scotland and UEFA.
    LEAGUES = ("2,5,8,9,12,14,17,20,24,27,39,44,45,501,504,507,510,513,516,519,525,528,"
               "1092,1328,1506,1593,2286,2398")
    MAC_PREFS = os.path.expanduser("~/Library/Containers/com.commentator.FootballCommentator.public/Data/"
                                   "Library/Preferences/com.commentator.FootballCommentator.public.plist")

    @classmethod
    def token(cls):
        if os.environ.get("VIDI_TOKEN"):
            return os.environ["VIDI_TOKEN"].strip()
        path = os.path.expanduser("~/.config/vidiprinter/token")
        if os.path.exists(path):
            return open(path).read().strip()
        try:
            with open(cls.MAC_PREFS, "rb") as f:
                return plistlib.load(f)["sessionToken"]
        except (OSError, KeyError):
            sys.exit("No session token. Terminal may not be allowed to read Commentator Pro's saved one "
                     "(macOS protects other apps' data). Write the token to ~/.config/vidiprinter/token, "
                     "or set VIDI_TOKEN.")

    @classmethod
    def get(cls, path, tok=""):
        req = urllib.request.Request(cls.BASE + path, headers={"Authorization": f"Bearer {tok}"} if tok else {})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as err:
            if err.code in (401, 403):
                sys.exit("The server refused the token: it has expired or its subscription has lapsed. "
                         "Refresh it (see README) and run pick again.")
            raise


def broadcast_caps(surname):
    """McGree → McGREE, MacDonald → MacDONALD, Mackie → MACKIE (NameRules.swift)."""
    def word(w):
        for p in ("Mac", "Mc"):
            if w.startswith(p) and len(w) > len(p) and w[len(p)].isupper():
                return p + w[len(p):].upper()
        return w.upper()
    return re.sub(r"[^ -]+", lambda m: word(m.group(0)), surname)


PARTICLES = {"de", "da", "di", "do", "dos", "das", "du", "del", "della", "der", "den",
             "van", "von", "le", "la", "el", "al", "ter", "ten", "st", "st.", "mac", "bin", "ben"}
SURNAME_FIRST = {"KOR", "PRK", "CHN", "TPE", "HKG", "MAC"}


def display_name(first, last, full, nationality):
    if not last:
        words = (full or first or "").split()
        if len(words) < 2:
            first, last = "", " ".join(words)
        else:
            i = len(words) - 1
            while i > 1 and words[i - 1].lower() in PARTICLES:
                i -= 1
            first, last = " ".join(words[:i]), " ".join(words[i:])
    last = broadcast_caps(last)
    parts = [last, first] if (nationality or "").upper() in SURNAME_FIRST else [first or "", last]
    return " ".join(p for p in parts if p)


def scorer(e):
    name, tag = e.get("player") or "", ""
    m = re.search(r" \([^)]*\)$", name)
    if m:
        name, tag = name[:m.start()], m.group(0)
    return display_name(e.get("playerFirstName"), e.get("playerLastName"), name, e.get("playerNationality")) + tag


def usable(e):
    return sorted((i for i in e.get("insights") or []
                   if i["kind"] not in GONE and len(i["text"]) <= LONGEST_LINE),
                  key=lambda i: -i["priority"])


# Rules that read as the same kind of stat count as one type, so the page
# never shows, say, a comeback and an away comeback.
SAME_TYPE = {
    "ft_hat_trick": "hat_trick",
    "away_comeback": "comeback", "comeback_draw": "comeback", "turnaround": "comeback",
    "table_knock_on": "table",
    "league_drought": "drought",
    "scoring_streak": "scoring_run",
    "first_away_win": "first_win_in", "h2h_first_win": "first_win_in", "h2h_first_away_win": "first_win_in",
    "venue_win_run": "win_run", "h2h_win_run": "win_run",
    "venue_unbeaten_run": "unbeaten_run", "h2h_unbeaten_run": "unbeaten_run",
    "venue_losing_run": "losing_run", "form_losses": "losing_run",
    "venue_winless_run": "winless_run",
    "form_one_win": "form",
    "clean_sheet_drought_over": "clean_sheet", "clean_sheet_milestone": "clean_sheet",
    "clean_sheet_top": "clean_sheet", "first_clean_sheet": "clean_sheet",
}


def stat_type(line):
    return SAME_TYPE.get(line["kind"], line["kind"])


def choose(entries, n, per_league, types, per_match=1):
    """Each row led by a stat type no other row has (`types`, shared across
    calls and added to), the strongest first. A row's lead is its best line
    of a type still free."""
    def lead(e):
        return next((i for i in e["_lines"] if stat_type(i) not in types), None)

    picked, leagues, matches = [], {}, {}
    pool = list(entries)
    while len(picked) < n:
        options = [(l["priority"] + FAVOURED.get(e.get("leagueId"), 0), e, l) for e in pool
                   if leagues.get(e.get("leagueId"), 0) < per_league
                   and matches.get(e["fixtureId"], 0) < per_match
                   and (l := lead(e))]
        if not options:
            break
        _, e, l = max(options, key=lambda o: o[0])
        pool.remove(e)
        picked.append(e)
        e["_lead"] = l
        types.add(stat_type(l))
        leagues[e.get("leagueId")] = leagues.get(e.get("leagueId"), 0) + 1
        matches[e["fixtureId"]] = matches.get(e["fixtureId"], 0) + 1
    return picked


def shown_lines(rows):
    """Each row's lead line, then a strong second line whose type isn't
    already on the page. `rows` are shortlist rows, top of the page first."""
    types = {r["lead"]["type"] for r in rows}
    out = []
    for r in rows:
        shown = [r["lead"]["text"]]
        for i in r["others"]:
            if len(shown) >= LINES_PER_ROW:
                break
            if i["priority"] >= SECOND_LINE_MIN and i["type"] not in types:
                shown.append(i["text"])
                types.add(i["type"])
        out.append(shown)
    return out


def weekend_days(saturday, today):
    days = [saturday + dt.timedelta(days=k) for k in (-1, 0, 1, 2)]
    return [d for d in days if d <= today]


def dates_text(days):
    fmt = lambda d, year: f"{d.day} {d:%B}" + (f" {d.year}" if year else "")
    if len(days) == 1:
        return f"{days[0]:%A} {fmt(days[0], True)}"
    a, b = days[0], days[-1]
    return f"{fmt(a, a.year != b.year)} to {fmt(b, True)}"


def pick(weekend, goals_n, fts_n, dry):
    """Fetch the weekend, write its top rows to shortlist.json, then ask
    which to show (when run in a terminal)."""
    api = Server
    tok = api.token()
    today = dt.date.today()
    if weekend:
        saturday = dt.date.fromisoformat(weekend)
    else:
        saturday = today - dt.timedelta(days=(today.weekday() - 5) % 7)
    days = weekend_days(saturday, today)
    if not days:
        sys.exit(f"The weekend of {saturday} hasn't started yet.")

    codes = {l["leagueId"]: l.get("code") or "" for l in api.get("/v1/leagues/catalog", "")["leagues"]}
    short = {c["id"]: c["short"] for c in api.get("/v1/clubs/short-names", "")}

    entries, played = [], []
    for d in days:
        es = api.get(f"/v1/vidiprinter?date={d}&leagues={api.LEAGUES}", tok)["entries"]
        print(f"{d:%a %d %b}: {len(es)} entries, {sum(1 for e in es if e.get('insights'))} with lines")
        if es:
            played.append(d)
        entries += es

    ruled_out = {(e["fixtureId"], e.get("playerId") or e.get("player")) for e in entries if e["kind"] == "noGoal"}
    for e in entries:
        e["_lines"] = usable(e)
    goals = [e for e in entries if e["kind"] == "goal" and e.get("player") and e["_lines"]
             and (e["fixtureId"], e.get("playerId") or e.get("player")) not in ruled_out]
    fts = [e for e in entries if e["kind"] == "fullTime" and e["_lines"]]

    types = set()
    chosen = choose(goals, goals_n, PER_LEAGUE_GOALS, types)
    used = {e["fixtureId"] for e in chosen}
    chosen += choose([e for e in fts if e["fixtureId"] not in used], fts_n, 1, types)
    if not chosen:
        sys.exit("No rows with stat lines that weekend; nothing is written.")
    if len(chosen) < goals_n + fts_n:
        print(f"Only {len(chosen)} different stat types that weekend, so {len(chosen)} rows.")
    # The strongest first, goals and full times together.
    chosen.sort(key=lambda e: -(e["_lead"]["priority"] + FAVOURED.get(e.get("leagueId"), 0)))

    def club(name, cid, side, e):
        n = short.get(cid, name)
        return n.upper() if e.get("emphasis") == side else n

    rows = []
    for e in chosen:
        row = {
            "code": codes.get(e.get("leagueId"), ""),
            "label": "GOAL" if e["kind"] == "goal" else "FT",
            "colour": "yellow" if e["kind"] == "goal" else "cyan",
            "score": f"{club(e['homeTeam'], e['homeTeamId'], 'home', e)} {e['homeScore']}-{e['awayScore']} "
                     f"{club(e['awayTeam'], e['awayTeamId'], 'away', e)}",
        }
        if e["kind"] == "goal":
            row["player"] = f"{scorer(e)} {e.get('minute') or ''}".strip()
            if e.get("assist"):
                row["assist"] = display_name(None, None, e["assist"], None)
        row["lead"] = {"text": e["_lead"]["text"], "type": stat_type(e["_lead"])}
        row["others"] = [{"text": i["text"], "type": stat_type(i), "priority": i["priority"]}
                         for i in e["_lines"] if i is not e["_lead"]]
        rows.append(row)

    print(f"\nThe top {len(rows)} of {len(goals)} goals and {len(fts)} full times with lines, "
          "strongest first, each a different type of stat:\n")
    show_shortlist(rows)
    if dry:
        print("\n--dry-run: nothing written.")
        return
    with open(SHORTLIST, "w") as f:
        json.dump({"_help": "Written by `site.py pick`. Choose from it with `site.py top`.",
                   "dates": dates_text(played), "rows": rows}, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"\nWrote {os.path.relpath(SHORTLIST, ROOT)}")
    if sys.stdin.isatty():
        top(ask(len(rows)))
    else:
        print(f"Now choose your {TOP}, top of the page first: python3 site.py top 3 1 7 2 9 5")


def show_shortlist(rows):
    for n, r in enumerate(rows, 1):
        print(f"{n:>3}  {r['code']:4} {r['label']:4} {r['score']}" + (f"  {r['player']}" if r.get("player") else ""))
        print(f"           › {r['lead']['text']}   [{r['lead']['type']}]")
        second = next((i for i in r["others"] if i["priority"] >= SECOND_LINE_MIN), None)
        if second:
            print(f"           + {second['text']}   [{second['type']}, if no other row has it]")


def ask(n):
    while True:
        reply = input(f"\nYour {min(TOP, n)}, in order, top of the page first (e.g. 3 1 7 2 9 5): ")
        try:
            return parse_choice(reply.replace(",", " ").split(), n)
        except ValueError as err:
            print(err)


def parse_choice(args, n):
    try:
        picks = [int(a) for a in args]
    except ValueError:
        raise ValueError("Give the rows' numbers, separated by spaces.")
    if not picks:
        raise ValueError("Give at least one number.")
    if bad := [p for p in picks if not 1 <= p <= n]:
        raise ValueError(f"The shortlist runs from 1 to {n}; {', '.join(map(str, bad))} isn't on it.")
    if len(set(picks)) < len(picks):
        raise ValueError("Each row once only.")
    return picks


def top(picks):
    """Write the chosen shortlist rows to highlights.json, top of the page
    first, then build. The page prints from the bottom up, so the first row
    chosen types last and finishes on top."""
    if not os.path.exists(SHORTLIST):
        sys.exit("No shortlist yet: run python3 site.py pick first.")
    sl = load(SHORTLIST)
    try:
        picks = parse_choice(picks, len(sl["rows"])) if picks and isinstance(picks[0], str) else picks
    except ValueError as err:
        sys.exit(str(err))
    if len(picks) != min(TOP, len(sl["rows"])):
        print(f"Note: {len(picks)} rows, not {TOP}.")
    chosen = [sl["rows"][p - 1] for p in picks]
    rows = []
    for r, lines in zip(chosen, shown_lines(chosen)):
        row = {k: v for k, v in r.items() if k not in ("lead", "others")}
        row["lines"] = lines
        rows.append(row)
    rows.reverse()                       # highlights.json is in print order
    print("\nThe feed, top of the page first:\n")
    for r in reversed(rows):
        print(f"  {r['code']:4} {r['label']:4} {r['score']}" + (f"  {r['player']}" if r.get("player") else ""))
        for l in r["lines"]:
            print(f"            › {l}")
    data = {
        "_help": "The feed on the website, in the order it prints (the last row ends up at the top). "
                 "Written by `site.py top`; edit by hand if you like, then run `site.py build`. "
                 "Colours: yellow, cyan, green, red, magenta, grey.",
        "dates": sl["dates"],
        "rows": rows,
    }
    with open(HIGHLIGHTS, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"\nWrote {os.path.relpath(HIGHLIGHTS, ROOT)}")
    build()


# MARK: building

def load(path):
    text = open(path).read()
    # A comma left before a closing ] or } (deleting the last line of a list,
    # say) is forgiven; it's the easiest slip when editing by hand. Strings
    # are matched first so a comma inside one is never touched.
    text = re.sub(r'("(?:[^"\\]|\\.)*")|,(\s*[\]}])', lambda m: m.group(1) or m.group(2), text)
    try:
        return json.loads(text)
    except json.JSONDecodeError as err:
        sys.exit(f"{os.path.relpath(path, ROOT)}, line {err.lineno}: {err.msg}. Look there for a missing "
                 "comma between items, or a missing or unescaped \" (write \\\" inside text).")


def esc(s):
    return html.escape(str(s), quote=True)


def rich(s):
    """Escaped, with ~~words~~ struck through."""
    return re.sub(r"~~(.+?)~~", r'<span class="strike">\1</span>', esc(s))


def colour(c, where):
    if c not in COLOURS:
        sys.exit(f"{where}: colour {c!r} isn't one of {', '.join(sorted(COLOURS))}.")
    return f"c-{c}"


def row_html(code, label, col, title, player=None, assist=None, lines=(), where=""):
    out = [f'<div class="row"><span class="code">{esc(code)}</span><div>',
           f'<div class="head"><span class="lab {colour(col, where)}">{esc(label)}</span>'
           f'<span class="score">{rich(title)}</span></div>']
    if player:
        out.append(f'<div class="player">{esc(player)}</div>')
    if assist:
        out.append(f'<div class="assist">Assist: {esc(assist)}</div>')
    for l in lines:
        out.append(f'<div class="ins"><span class="chev">›</span><span>{rich(l)}</span></div>')
    out.append("</div></div>")
    return "".join(out)


def spoken_player(player):
    """Archie GRAY 25' → Archie GRAY, 25 minutes (a screen reader says the ' as
    "apostrophe" or "prime")."""
    m = re.search(r" (\d+)(?:\+(\d+))?'$", player)
    if not m:
        return player
    when = f"{m.group(1)} plus {m.group(2)} minutes" if m.group(2) else f"{m.group(1)} minutes"
    return f"{player[:m.start()]}, {when}"


def feed_text(r):
    """One feed row as a sentence or two, for screen readers."""
    parts = [f"{esc(r.get('code', ''))} {esc(r['label'])}: {rich(r['score'])}.".lstrip()]
    if r.get("player"):
        parts.append(f"{esc(spoken_player(r['player']))}.")
    if r.get("assist"):
        parts.append(f"Assist: {esc(r['assist'])}.")
    parts += [rich(l) + ("" if l.rstrip().endswith((".", "!", "?")) else ".") for l in r.get("lines", [])]
    return "<li>" + " ".join(parts) + "</li>"


def feature_text(f):
    """One feature as a heading and its lines, for screen readers."""
    return (f"<h3>{esc(f['label'])}: {rich(f['title'])}</h3>"
            + "".join(f"<p>{rich(l)}</p>" for l in f.get("lines", [])))



def build():
    c = load(CONTENT)
    h = load(HIGHLIGHTS) if os.path.exists(HIGHLIGHTS) else {"dates": "", "rows": []}
    url = (c.get("appStoreUrl") or "").strip()
    typing = c.get("typing") or {}
    speeds = {}
    for k, default in (("feed", 36), ("features", 70)):
        v = typing.get(k, default)
        if not isinstance(v, (int, float)) or not 5 <= v <= 1000:
            sys.exit(f"content.json: typing.{k} should be a number of characters a second, 5 to 1000, not {v!r}.")
        speeds[k] = v

    feed = [row_html(r.get("code", ""), r["label"], r.get("colour", "yellow"), r["score"],
                     r.get("player"), r.get("assist"), r.get("lines", []), where=f"highlights row {n}")
            for n, r in enumerate(h["rows"], 1)]
    feats = [row_html(f["code"], f["label"], f.get("colour", "cyan"), f["title"], lines=f.get("lines", []),
                      where=f"features item {n}")
             for n, f in enumerate(c["features"], 1)]

    if url:
        get_link = f'<a class="get" href="{esc(url)}">{esc(c["header"]["getApp"])}</a>'
        store = (f'<a class="badge" href="{esc(url)}"><img src="app-store-badge.svg" '
                 f'alt="Download on the App Store" width="144" height="48"></a>')
    else:
        get_link = f'<a class="get" href="#get">{esc(c["header"]["comingSoon"])}</a>'
        store = f'<a class="store soon" aria-disabled="true">{esc(c["download"]["comingSoon"])}</a>'

    computed = {
        "feed_rows": "\n".join(reversed(feed)),     # newest at the top
        "feature_rows": "\n".join(feats),
        # The rows type out letter by letter, so screen readers get these
        # complete copies instead (the typed rows are hidden from them).
        "feed_text": "\n".join(feed_text(r) for r in reversed(h["rows"])),
        "feature_text": "\n".join(feature_text(f) for f in c["features"]),
        "get_link": get_link,
        "store_button": store,
        "typing_speeds": json.dumps(speeds),
        # Changes whenever style.css does, so phones fetch the new styles
        # straight away instead of using a saved copy for up to 10 minutes.
        "style_version": hashlib.sha256(open(STYLE, "rb").read()).hexdigest()[:10],
    }
    plain = {"feed_note": c["feedNote"].replace("{dates}", h.get("dates", ""))}

    def lookup(key):
        v = c
        for part in key.split("."):
            if not isinstance(v, dict) or part not in v:
                sys.exit(f"template.html asks for {key!r}, which content.json doesn't have.")
            v = v[part]
        return v

    def fill(template, extra):
        values = {**computed, **extra}
        page = open(template).read()
        page = re.sub(r"\{\{\{([\w.]+)\}\}\}", lambda m: values[m.group(1)] if m.group(1) in values
                      else rich(lookup(m.group(1))), page)
        return re.sub(r"\{\{([\w.]+)\}\}", lambda m: esc(plain[m.group(1)]) if m.group(1) in plain
                      else esc(lookup(m.group(1))), page)

    site = c["site"]
    base = site["url"].rstrip("/")
    n_comps = sum(len(g["competitions"]) for g in c["coverage"]["groups"])
    # Every page: its file in docs/, its address, its title and description,
    # and the way back to the site's root from it.
    pages = [{"key": "home", "out": OUT, "path": "/", "root": "", "title": c["page"]["title"],
              "description": c["page"]["description"]},
             {"key": "privacy", "out": PRIVACY_OUT, "path": "/privacy.html", "root": "",
              "title": f"{site['name']} Privacy Policy", "link": c["footer"]["privacyLink"],
              "description": f"How the {site['name']} app for iPhone, iPad and Mac handles personal data."}]
    for p in c["pages"]:
        pages.append({"key": p["slug"], "out": os.path.join(DOCS, p["slug"], "index.html"),
                      "path": f"/{p['slug']}/", "root": "../", "title": p["title"],
                      "description": p["description"], "link": p["link"]})

    def footer_links(here):
        """The other pages, for the footer: the new pages first, then privacy."""
        order = [p for p in pages if p["key"] not in ("home", "privacy")] + [pages[1]]
        return "\n".join(f'    <a href="{here["root"]}{p["path"].lstrip("/")}">{esc(p["link"])}</a>'
                         for p in order if p is not here)

    def page_body(p):
        if p["key"] == "privacy":
            return open(PRIVACY).read()
        if p["key"] == "coverage":
            return coverage_html(c, n_comps)
        if p["key"] == "faq":
            return faq_html(c, n_comps)
        return open(os.path.join(PAGES, p["key"] + ".html")).read().replace("{competitions}", str(n_comps))

    os.makedirs(DOCS, exist_ok=True)
    for p in pages:
        os.makedirs(os.path.dirname(p["out"]), exist_ok=True)
        extra = {"head": head_html(c, p, base, structured_data(c, p, base, n_comps)),
                 "root": p["root"],
                 "footer_links": footer_links(p),
                 # Away from the home page, the button leads to the home page's button.
                 "get_link_home": get_link.replace('href="#get"', f'href="{p["root"] or "./"}#get"')}
        if p["key"] != "home":
            extra["body"] = page_body(p)
        with open(p["out"], "w") as f:
            f.write(fill(TEMPLATE if p["key"] == "home" else PAGE_TEMPLATE, extra))

    shutil.copyfile(BADGE, os.path.join(DOCS, "app-store-badge.svg"))
    shutil.copytree(IMAGES, os.path.join(DOCS, "images"), dirs_exist_ok=True)
    with open(STYLE) as src, open(os.path.join(DOCS, "style.css"), "w") as f:
        f.write(src.read())
    with open(os.path.join(DOCS, "robots.txt"), "w") as f:
        f.write(robots_txt(base))
    with open(os.path.join(DOCS, "sitemap.xml"), "w") as f:
        f.write(sitemap_xml(base, pages))
    with open(os.path.join(DOCS, "llms.txt"), "w") as f:
        f.write(llms_txt(c, base, pages, n_comps))
    print(f"Built {os.path.relpath(OUT, ROOT)}: {len(feed)} feed rows, {len(feats)} features, "
          + ("App Store link set." if url else "no App Store link yet (shows coming soon)."))
    print(f"Built {len(pages) - 1} more pages, robots.txt, sitemap.xml and llms.txt.")


# MARK: search engines and AI assistants

def head_html(c, p, base, data):
    """The <head> of a page: title, description, canonical address, link
    previews (Open Graph and X), Apple's Smart App Banner and structured data."""
    site = c["site"]
    image = f"{base}/{site['image']}"
    canonical = base + p["path"]
    tags = [
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">',
        f"<title>{esc(p['title'])}</title>",
        f'<meta name="description" content="{esc(p["description"])}">',
        '<meta name="theme-color" content="#000000">',
        f'<link rel="canonical" href="{esc(canonical)}">',
        f'<meta name="apple-itunes-app" content="app-id={esc(site["appId"])}">',
        f'<meta property="og:type" content="website">',
        f'<meta property="og:site_name" content="{esc(site["name"])}">',
        f'<meta property="og:locale" content="en_GB">',
        f'<meta property="og:url" content="{esc(canonical)}">',
        f'<meta property="og:title" content="{esc(p["title"])}">',
        f'<meta property="og:description" content="{esc(p["description"])}">',
        f'<meta property="og:image" content="{esc(image)}">',
        '<meta property="og:image:width" content="1200">',
        '<meta property="og:image:height" content="630">',
        f'<meta property="og:image:alt" content="{esc(site["imageAlt"])}">',
        '<meta name="twitter:card" content="summary_large_image">',
        f'<link rel="icon" href="{FAVICON}">',
        f'<link rel="sitemap" type="application/xml" href="{base}/sitemap.xml">',
    ]
    if data:
        # "</" can't appear inside a <script>; JSON allows "<\/" for it.
        tags.append('<script type="application/ld+json">\n'
                    + json.dumps(data, ensure_ascii=False, indent=1).replace("</", "<\\/") + "\n</script>")
    return "\n".join(tags)


def structured_data(c, p, base, n_comps):
    """schema.org JSON-LD: the app and its maker on the home page, the
    questions on the FAQ, and on every page, what the page is about."""
    site = c["site"]
    org_id, app_id, web_id = f"{base}/#organization", f"{base}/#app", f"{base}/#website"
    page = {"@type": "FAQPage" if p["key"] == "faq" else "WebPage", "@id": base + p["path"],
            "url": base + p["path"], "name": p["title"], "description": p["description"],
            "inLanguage": "en-GB", "isPartOf": {"@id": web_id}, "about": {"@id": app_id}}
    if p["key"] == "faq":
        page["mainEntity"] = [{"@type": "Question", "name": q["q"],
                               "acceptedAnswer": {"@type": "Answer", "text": q["a"].replace("{competitions}", str(n_comps))}}
                              for q in c["faq"]]
    graph = [page]
    if p["key"] == "home":
        street, town, postcode, country = site["address"]
        sub = lambda name, price, period: {
            "@type": "Offer", "name": name, "price": price, "priceCurrency": "GBP", "eligibleRegion": "GB",
            "priceSpecification": {"@type": "UnitPriceSpecification", "price": price, "priceCurrency": "GBP",
                                   "billingDuration": period},
            "description": "Starts with a one-week free trial."}
        graph += [
            {"@type": "Organization", "@id": org_id, "name": site["company"], "url": base + "/",
             "email": site["email"], "identifier": site["companyNumber"],
             "address": {"@type": "PostalAddress", "streetAddress": street, "addressLocality": town,
                         "postalCode": postcode, "addressCountry": country}},
            {"@type": "WebSite", "@id": web_id, "url": base + "/", "name": site["name"], "inLanguage": "en-GB",
             "publisher": {"@id": org_id}},
            {"@type": "MobileApplication", "@id": app_id, "name": site["name"], "url": base + "/",
             "description": c["page"]["description"],
             "applicationCategory": "SportsApplication", "operatingSystem": site["platforms"],
             "image": f"{base}/{site['image']}", "inLanguage": "en-GB",
             "countriesSupported": "GB", "installUrl": c["appStoreUrl"], "sameAs": [c["appStoreUrl"]],
             "publisher": {"@id": org_id}, "author": {"@id": org_id},
             "offers": [
                 {"@type": "Offer", "name": "Free download", "price": "0", "priceCurrency": "GBP",
                  "eligibleRegion": "GB", "url": c["appStoreUrl"],
                  "description": f"Free download. A subscription, with a one-week free trial, then "
                                 f"£{site['priceMonthly']} a month or £{site['priceAnnual']} a year."},
                 sub(f"{site['name']} Monthly", site["priceMonthly"], "P1M"),
                 sub(f"{site['name']} Annual", site["priceAnnual"], "P1Y")]},
        ]
    else:
        graph.append({"@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": site["name"], "item": base + "/"},
            {"@type": "ListItem", "position": 2, "name": p.get("link", p["title"]), "item": base + p["path"]}]})
    return {"@context": "https://schema.org", "@graph": graph}


def linked(text, c):
    """Escaped, with the support address and the competitions page linked."""
    s = esc(text)
    email = c["site"]["email"]
    s = s.replace(email, f'<a href="mailto:{email}">{email}</a>')
    return s.replace("the competitions page", '<a href="../coverage/">the competitions page</a>')


def coverage_html(c, n_comps):
    cov = c["coverage"]
    countries = sum(1 for g in cov["groups"] if g["name"] != "UEFA")
    out = ['<p class="eyebrow">Vidiprinter+</p>',
           "<h1>Competitions</h1>",
           f'<p class="lede"><strong>{n_comps}</strong> competitions in <strong>{countries}</strong> countries, '
           f"plus the UEFA club competitions. {esc(cov['intro'])}</p>"]
    for g in cov["groups"]:
        out.append(f'<section class="comps"><h2 class="section-title">'
                   f'{esc(g["name"])}</h2><ul>')
        out += [f"<li>{esc(x)}</li>" for x in g["competitions"]]
        out.append("</ul></section>")
    out.append('<p class="policy-note">Questions about price, the free trial or devices? See the '
               '<a href="../faq/">FAQ</a>.</p>')
    return "\n".join(out)


def faq_html(c, n_comps):
    out = ['<p class="eyebrow">Vidiprinter+</p>', "<h1>FAQ</h1>", '<div class="faq">']
    for q in c["faq"]:
        out.append(f'<section><h2 class="section-title">{esc(q["q"])}</h2>'
                   f'<p>{linked(q["a"].replace("{competitions}", str(n_comps)), c)}</p></section>')
    out.append("</div>")
    return "\n".join(out)


def robots_txt(base):
    """Everything is open to every crawler, search engines and AI assistants
    alike. The named groups say so explicitly, for crawlers that look only
    for their own name."""
    groups = ["User-agent: *\nAllow: /"] + [f"User-agent: {name}\nAllow: /" for name in CRAWLERS]
    return "\n\n".join(groups) + f"\n\nSitemap: {base}/sitemap.xml\n"


def sitemap_xml(base, pages):
    urls = "".join(f"  <url><loc>{esc(base + p['path'])}</loc></url>\n" for p in pages)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + urls + "</urlset>\n")


def llms_txt(c, base, pages, n_comps):
    """A plain summary for AI assistants (llmstxt.org)."""
    site = c["site"]
    comps = "\n".join(f"- {g['name']}: {', '.join(g['competitions'])}" for g in c["coverage"]["groups"])
    links = "\n".join(f"- [{p.get('link', 'Home')}]({base}{p['path']}): {p['description']}" for p in pages)
    return f"""# {site['name']}

> {site['name']} is a live football scores app for iPhone, iPad and Mac, on the UK App Store. It's a vidiprinter: every goal, red card, missed penalty and result, typed out the moment it happens, with a stat line on what it means (debuts, hat-tricks, scoring runs, droughts ended, milestones, comebacks, table moves).

## Key facts

- Platforms: iPhone (with layouts made for iPhone Duo), iPad and Mac (macOS 14 or later). One subscription covers all three.
- Price: free download, then a subscription of £{site['priceMonthly']} a month or £{site['priceAnnual']} a year. Both plans start with a one-week free trial.
- Availability: United Kingdom App Store only.
- Coverage: {n_comps} competitions: England from the Premier League to the National League North and South, the Women's Super League and WSL 2, the English and Scottish cups, Scotland from the Premiership to League Two, the UEFA club competitions, Europe's top leagues and MLS.
- Features: live goal feed with stat lines; full-time lines; alerts for line-ups, kick-off, goals, red cards, missed penalties, half time and full time; Live Activities; Home Screen widgets; league tables sortable by form, home and away, goals and xG; club pages; hide a club's matches to avoid spoilers; share any stat line as an image; on iPhone Duo, every tab spread across both pages opened out, and the feed above the fold stood up; Mac menu bar count and desktop widgets.
- No ads, no betting promotions, no accounts, no tracking.
- Data: match data licensed from Sportmonks. Stat lines are written by rules from that data, not by generative AI.
- Made by {site['company']}, registered in England and Wales (company number {site['companyNumber']}).
- Support: {site['email']}

## Competitions

{comps}

## Pages

{links}

## Links

- [{site['name']} on the App Store]({c['appStoreUrl']})
- [Privacy policy]({base}/privacy.html)
"""


# MARK: publishing

def publish():
    """Commit the built page and its sources, and push: GitHub Pages then
    serves the new page within a minute or two."""
    build()
    git = lambda *a: subprocess.run(["git", "-C", HERE, *a], check=True)
    git("add", "content.json", "highlights.json", "template.html", "page-template.html", "privacy.html",
        "pages", "images", "style.css", "app-store-badge.svg", "docs")
    if subprocess.run(["git", "-C", HERE, "diff", "--cached", "--quiet"]).returncode == 0:
        print("Nothing has changed since the last publish.")
        return
    dates = load(HIGHLIGHTS).get("dates", "")
    git("commit", "-q", "-m", f"Update the website: {dates}" if dates else "Update the website")
    git("push", "-q")
    print("Pushed. The live site updates in a minute or two.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=["pick", "top", "build", "publish"])
    p.add_argument("rows", nargs="*", help="top: the shortlist numbers to show, top of the page first")
    p.add_argument("--weekend", help="pick: the weekend's Saturday, yyyy-MM-dd (default: the latest)")
    p.add_argument("--goals", type=int, default=7, help="pick: how many goals on the shortlist (default 7)")
    p.add_argument("--fulltimes", type=int, default=3, help="pick: how many full times on the shortlist (default 3)")
    p.add_argument("--dry-run", action="store_true", help="pick: print the shortlist, write nothing")
    a = p.parse_args()
    if a.rows and a.command != "top":
        p.error("row numbers go with top")
    if a.command == "pick":
        pick(a.weekend, a.goals, a.fulltimes, a.dry_run)
    elif a.command == "top":
        if not a.rows:
            if not os.path.exists(SHORTLIST):
                sys.exit("No shortlist yet: run python3 site.py pick first.")
            sl = load(SHORTLIST)
            show_shortlist(sl["rows"])
            top(ask(len(sl["rows"])))
        else:
            top(a.rows)
    elif a.command == "publish":
        publish()
    else:
        build()
