"""Draws the "On GitHub" cards in the profile README from public GitHub data.

Run by .github/workflows/stats.yml. Uses only the Python standard library.
Glyph outlines in glyphs.json come from DM Sans and Archivo Black (SIL Open Font License).
"""
import colorsys
import json
import os
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

LOGIN = "SiamFS"
UTC_OFFSET = 6  # Dhaka
HERE = Path(__file__).parent
OUT = HERE.parent.parent / "assets"
FONTS = json.loads((HERE / "glyphs.json").read_text())
THEMES = {
    "dark": dict(bg="#0d1117", line="#2e343b", ink="#f0f6fc", mut="#9198a1", empty="#161b22"),
    "light": dict(bg="#ffffff", line="#d1d9e0", ink="#1f2328", mut="#59636e", empty="#ebedf0"),
}


# ---------- data ----------

def query(q, **variables):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        json.dumps({"query": q, "variables": variables}).encode(),
        {"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "User-Agent": LOGIN},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        body = json.load(r)
    if body.get("errors"):
        raise SystemExit(f"GitHub API error: {body['errors']}")
    return body["data"]


def fetch():
    now = datetime.now(timezone.utc)
    user = query("""query($l:String!){user(login:$l){id createdAt pullRequests{totalCount}
        repositories(ownerAffiliations:OWNER,privacy:PUBLIC){totalCount}
        repositoriesContributedTo(contributionTypes:[COMMIT,PULL_REQUEST,ISSUE,REPOSITORY]){totalCount}
        contributionsCollection{contributionCalendar{weeks{contributionDays{date contributionCount}}}}}}""", l=LOGIN)["user"]
    joined = datetime.fromisoformat(user["createdAt"].replace("Z", "+00:00"))

    total, commits, langs, colors = 0, 0, Counter(), {}
    for year in range(joined.year, now.year + 1):
        c = query("""query($l:String!,$a:DateTime!,$b:DateTime!){user(login:$l){contributionsCollection(from:$a,to:$b){
            totalCommitContributions contributionCalendar{totalContributions}
            commitContributionsByRepository(maxRepositories:100){contributions{totalCount}
            repository{primaryLanguage{name color}}}}}}""", l=LOGIN, a=f"{year}-01-01T00:00:00Z", b=f"{year}-12-31T23:59:59Z")
        c = c["user"]["contributionsCollection"]
        total += c["contributionCalendar"]["totalContributions"]
        commits += c["totalCommitContributions"]
        for r in c["commitContributionsByRepository"]:
            lang = r["repository"]["primaryLanguage"]
            if lang and lang["name"] != "Jupyter Notebook":
                langs[lang["name"]] += r["contributions"]["totalCount"]
                colors[lang["name"]] = lang["color"] or "#888888"

    hours = [0] * 24
    since = (now - timedelta(days=365)).strftime("%Y-%m-%dT%H:%M:%SZ")
    repos = query("""query($l:String!,$id:ID!,$s:GitTimestamp!){user(login:$l){repositories(first:50,ownerAffiliations:OWNER,
        privacy:PUBLIC,isFork:false,orderBy:{field:PUSHED_AT,direction:DESC}){nodes{defaultBranchRef{target{...on Commit{
        history(first:100,since:$s,author:{id:$id}){nodes{authoredDate}}}}}}}}}""", l=LOGIN, id=user["id"], s=since)
    for r in repos["user"]["repositories"]["nodes"]:
        for n in ((r["defaultBranchRef"] or {}).get("target") or {}).get("history", {}).get("nodes", []):
            t = datetime.fromisoformat(n["authoredDate"].replace("Z", "+00:00")) + timedelta(hours=UTC_OFFSET)
            hours[t.hour] += 1

    weeks = user["contributionsCollection"]["contributionCalendar"]["weeks"]
    return dict(
        total=total, commits=commits, joined=joined.year,
        repos=user["repositories"]["totalCount"], prs=user["pullRequests"]["totalCount"],
        contributed=user["repositoriesContributedTo"]["totalCount"],
        weeks=[(w["contributionDays"][0]["date"], sum(d["contributionCount"] for d in w["contributionDays"])) for w in weeks],
        langs=[(n, c, colors[n]) for n, c in langs.most_common(5)], hours=hours,
    )


# ---------- drawing ----------

def width(s, font, size):
    f = FONTS[font]
    return sum(f["glyphs"][c][0] for c in s) * size / f["upm"]


def text(s, x, y, size, font, fill):
    f = FONTS[font]
    k, pen, out = size / f["upm"], 0, []
    for c in s:
        adv, d = f["glyphs"][c]
        if d:
            out.append(f'<path transform="translate({pen})" d="{d}"/>')
        pen += adv
    return f'<g fill="{fill}" transform="translate({x:g} {y:g})scale({k:.5f} {-k:.5f})">{"".join(out)}</g>'


def cells(spots, pitch, size, x0, y0):
    return "".join(f"M{round(x0 + i * pitch, 1):g} {round(y0 + j * pitch, 1):g}h{size}v{size}h-{size}z" for i, j in spots)


def rainbow(f, theme):
    r, g, b = colorsys.hls_to_rgb((138 + 152 * f) / 360, 0.6 if theme == "dark" else 0.38, 0.75)
    return "#%02x%02x%02x" % tuple(round(v * 255) for v in (r, g, b))


def panel(w, h, t):
    return f'<rect x=".5" y=".5" width="{w - 1}" height="{h - 1}" rx="6" fill="{t["bg"]}" stroke="{t["line"]}"/>'


def bars(values, x0, y0, pitch, size, rows, t, theme):
    top = max(values) or 1
    out = [f'<path fill="{t["empty"]}" d="{cells([(i, j) for i in range(len(values)) for j in range(rows)], pitch, size, x0, y0)}"/>']
    for i, v in enumerate(values):
        n = max(1, round(v / top * rows)) if v else 0
        if n:
            f = i / (len(values) - 1)
            out.append(f'<path class="b" style="animation-delay:{f * .9:.2f}s" fill="{rainbow(f, theme)}" '
                       f'd="{cells([(i, rows - 1 - j) for j in range(n)], pitch, size, x0, y0)}"/>')
    return "".join(out)


STYLE = ("<style>@keyframes b{0%{opacity:0;transform:translateY(8px)}100%{opacity:1;transform:none}}"
         ".b{animation:b .5s both}@media(prefers-reduced-motion:reduce){.b{animation:none}}</style>")


def save(name, theme, w, h, title, body):
    (OUT / f"{name}-{theme}.svg").write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img">'
        f'<title>{title}</title>{STYLE}{"".join(body)}</svg>\n')


def short(n):
    return f"{n / 1000:.1f}k" if n >= 1000 else str(n)


def shares(langs):
    """Whole percentages that add up to exactly 100."""
    total = sum(c for _, c, _ in langs)
    raw = [c * 100 / total for _, c, _ in langs]
    out = [int(r) for r in raw]
    for i in sorted(range(len(raw)), key=lambda i: out[i] - raw[i])[: 100 - sum(out)]:
        out[i] += 1
    return out


def draw(d):
    for theme, t in THEMES.items():
        b = [panel(836, 190, t)]
        for k, (n, label) in enumerate([(f"{d['total']:,}", "contributions"), (str(d["repos"]), "public repos"), (str(d["joined"]), "joined GitHub")]):
            b += [text(n, 22, 44 + k * 52, 25, "D", t["ink"]), text(label, 22, 62 + k * 52, 13.5, "M", t["mut"])]
        pitch = 634 / len(d["weeks"])
        b.append(bars([c for _, c in d["weeks"]], 186, 24, pitch, round(pitch * .81, 1), 11, t, theme))
        last = -99
        for i, (date, _) in enumerate(d["weeks"]):
            day = datetime.fromisoformat(date)
            if day.day <= 7 and i - last >= 8 and i < len(d["weeks"]) - 3:
                b.append(text(day.strftime("%b"), round(186 + i * pitch, 1), 176, 13, "M", t["mut"]))
                last = i
        save("gh-year", theme, 836, 190, f"{d['total']:,} contributions. Chart: contributions by week over the last year", b)

        b = [panel(276, 150, t), text("What I did", 16, 29, 16, "B", t["ink"])]
        for k, (n, label) in enumerate([(short(d["commits"]), "commits"), (short(d["prs"]), "pull requests"), (short(d["contributed"]), "repos contributed to")]):
            b += [text(n, 16, 61 + k * 32, 22, "D", rainbow([0, .45, 1][k], theme)), text(label, 88, 60 + k * 32, 14.5, "M", t["mut"])]
        save("gh-numbers", theme, 276, 150, f"{short(d['commits'])} commits, {d['prs']} pull requests, contributed to {d['contributed']} repos", b)

        pct = shares(d["langs"])
        b = [panel(276, 150, t), text("Languages I commit in", 16, 29, 16, "B", t["ink"])]
        start = 0
        for k, ((name, _, color), p) in enumerate(zip(d["langs"], pct)):
            y = 53 + k * 20
            b.append(f'<path class="b" style="animation-delay:{k * .12:.2f}s" fill="{color}" d="{cells([(q // 10, q % 10) for q in range(start, start + p)], 9.8, 7.9, 16, 42)}"/>')
            b += [f'<path fill="{color}" d="M128 {y - 9}h9v9h-9z"/>', text(name, 144, y, 14, "M", t["ink"]),
                  text(f"{p}%", round(262 - width(f"{p}%", "M", 13), 1), y, 13, "M", t["mut"])]
            start += p
        save("gh-languages", theme, 276, 150, "Commits by language: " + ", ".join(f"{n} {p}%" for (n, _, _), p in zip(d["langs"], pct)), b)

        b = [panel(276, 150, t), text("When I commit", 16, 29, 16, "B", t["ink"]), bars(d["hours"], 16, 44, 10.2, 8.2, 8, t, theme)]
        for label, h in [("12am", 0), ("6am", 6), ("12pm", 12), ("6pm", 18)]:
            b.append(text(label, 16 + h * 10.2, 141, 12.5, "M", t["mut"]))
        save("gh-hours", theme, 276, 150, "Commits by hour of the day, Dhaka time", b)


if __name__ == "__main__":
    data = fetch()
    if not data["langs"] or not data["total"]:
        raise SystemExit("GitHub returned no activity, keeping the old cards")
    draw(data)
    print({k: v for k, v in data.items() if k != "weeks"})
