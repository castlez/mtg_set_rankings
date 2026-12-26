"""
Turns ranked.json and sets_summary.json (from mtg_rankings.py) into:
  report.md    markdown report
  report.html  the same report as a phone friendly page, no internet needed
"""
import datetime
import html
import json
import os
import re
import sys

ranked_path = "./ranked.json"
sets_summary_path = "./sets_summary.json"
all_cards_path = "./all_cards.json"
report_md_path = "./report.md"
report_html_path = "./report.html"
leaderboard_size = 20

group_titles = {
    "play/set/draft": "Play / Set / Draft boosters",
    "collector": "Collector boosters",
}
pack_names = {"default": "booster", "collector-special": "special edition collector"}


def read_json(path):
    if not os.path.exists(path):
        print(f"ERROR missing {path}, run mtg_rankings.py first")
        sys.exit(-1)
    with open(path, 'r', encoding='utf-8') as f:
        return json.loads(f.read())


def write_text(path, text):
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text)
    print(f"{path} written..")


def md_escape(text):
    return re.sub(r"([\\`*_\[\]<>~|])", r"\\\1", text)


def split_label(label):
    """'Sol Ring(1) [LTC] [foil]' -> ('Sol Ring #1', ['LTC', 'foil'])"""
    match = re.match(r"^(.*)\(([^()]*)\)((?: \[[^\]]+\])*)$", label)
    if not match:
        return label, []
    name, number, tags = match.groups()
    return f"{name} #{number}", re.findall(r"\[([^\]]+)\]", tags)


def money(value):
    return f"${value:,.2f}"


def load_sets():
    ranked = read_json(ranked_path)
    summary = read_json(sets_summary_path)
    if not all(group in summary for group in group_titles):
        print(f"ERROR {sets_summary_path} is in the old format, rerun mtg_rankings.py")
        sys.exit(-1)
    sets = []
    for set_label, groups in ranked.items():
        code = re.search(r"\((\w+)\)$", set_label).group(1)
        entry = {"label": set_label, "anchor": f"set-{code.lower()}", "groups": []}
        for group in group_titles:
            if not groups.get(group):
                continue
            cards = []
            for label, info in groups[group].items():
                name, notes = split_label(label)
                # which packs, only worth saying when it isn't obvious
                if info["found_in"] not in (["play"], ["default"], ["collector"]):
                    packs = [pack_names.get(p, p) for p in info["found_in"]]
                    notes.append(" + ".join(packs) + " packs")
                cards.append({"name": name, "notes": notes, "price": info["price"],
                              "url": info["url"].replace("(", "%28").replace(")", "%29")})
            entry["groups"].append({"key": group, "average": summary[group][set_label],
                                    "cards": cards})
        if entry["groups"]:
            sets.append(entry)
    sets.sort(key=lambda s: max(g["average"] for g in s["groups"]), reverse=True)
    return sets


def leaderboard(sets, group):
    rows = [(g["average"], s) for s in sets for g in s["groups"] if g["key"] == group]
    return sorted(rows, key=lambda row: row[0], reverse=True)[:leaderboard_size]


def build_markdown(sets, intro):
    lines = ["# MTG set rankings", "", md_escape(intro), ""]
    for group, title in group_titles.items():
        rows = leaderboard(sets, group)
        lines += [f"## Top {len(rows)}: {title}", ""]
        lines += [f"{i}. [{md_escape(s['label'])}](#{s['anchor']}) **{money(avg)}**"
                  for i, (avg, s) in enumerate(rows, 1)]
        lines.append("")
    lines += ["## All sets", ""]
    for s in sets:
        lines += [f"<a id=\"{s['anchor']}\"></a>", "", f"### {md_escape(s['label'])}", ""]
        for g in s["groups"]:
            lines += [f"**{group_titles[g['key']]}**, average {money(g['average'])}", ""]
            for i, c in enumerate(g["cards"], 1):
                notes = f" *{md_escape(', '.join(c['notes']))}*" if c["notes"] else ""
                lines.append(f"{i}. [{md_escape(c['name'])}]({c['url']}) **{money(c['price'])}**{notes}")
            lines.append("")
    return "\n".join(lines)


page_top = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>MTG set rankings</title>
<style>
:root{color-scheme:light dark;--bg:#fff;--fg:#1c1c1e;--dim:#62626a;--line:#dcdce0;--link:#0b57c4}
@media(prefers-color-scheme:dark){:root{--bg:#141416;--fg:#ececef;--dim:#a2a2ab;--line:#333338;--link:#8ab8ff}}
*{box-sizing:border-box}
body{margin:0 auto;max-width:720px;padding:16px;background:var(--bg);color:var(--fg);font:16px/1.4 system-ui,sans-serif}
h1{font-size:1.6rem;margin:.2em 0}h2{font-size:1.2rem;margin:1.6em 0 .4em}h3{font-size:1rem;margin:1em 0 .2em}
a{color:var(--link);text-decoration:none;overflow-wrap:anywhere}
.dim{color:var(--dim);font-size:.875rem}
input{width:100%;padding:12px;font-size:16px;border:1px solid var(--line);border-radius:8px;background:var(--bg);color:var(--fg)}
details{border-bottom:1px solid var(--line)}summary{padding:12px 0;cursor:pointer;font-weight:600}
ol{list-style:none;margin:0 0 12px;padding:0}
li{display:flex;gap:12px;justify-content:space-between;align-items:center;min-height:44px;padding:6px 0;border-top:1px solid var(--line)}
li a{display:block}li b{font-variant-numeric:tabular-nums;white-space:nowrap}
</style></head><body>
"""
page_bottom = """<script>
const sets=[...document.querySelectorAll('details.set')];
document.getElementById('find').addEventListener('input',e=>{
  const q=e.target.value.trim().toLowerCase();
  for(const s of sets)s.hidden=!s.textContent.toLowerCase().includes(q);
});
function openTarget(){const s=document.getElementById(location.hash.slice(1));
  if(s&&s.tagName==='DETAILS'){s.hidden=false;s.open=true;s.scrollIntoView();}}
addEventListener('hashchange',openTarget);openTarget();
</script></body></html>
"""


def build_html(sets, intro):
    esc = html.escape
    out = [page_top, f"<h1>MTG set rankings</h1><p class=\"dim\">{esc(intro)}</p>"]
    for group, title in group_titles.items():
        rows = leaderboard(sets, group)
        out.append(f"<details open><summary>Top {len(rows)}: {title}</summary><ol>")
        out += [f"<li><a href=\"#{s['anchor']}\">{i}. {esc(s['label'])}</a><b>{money(avg)}</b></li>"
                for i, (avg, s) in enumerate(rows, 1)]
        out.append("</ol></details>")
    out.append("<h2>All sets</h2><input id=\"find\" type=\"search\" "
               "placeholder=\"Find a set or card\" aria-label=\"Find a set or card\">")
    for s in sets:
        out.append(f"<details class=\"set\" id=\"{s['anchor']}\"><summary>{esc(s['label'])}</summary>")
        for g in s["groups"]:
            out.append(f"<h3>{group_titles[g['key']]}</h3>"
                       f"<p class=\"dim\">Average {money(g['average'])}</p><ol>")
            for i, c in enumerate(g["cards"], 1):
                notes = f"<span class=\"dim\">{esc(', '.join(c['notes']))}</span>" if c["notes"] else ""
                out.append(f"<li><span><a href=\"{esc(c['url'])}\">{i}. {esc(c['name'])}</a>{notes}</span>"
                           f"<b>{money(c['price'])}</b></li>")
            out.append("</ol>")
        out.append("</details>")
    out.append(page_bottom)
    return "\n".join(out)


all_sets = load_sets()
# the age of the downloaded card file is the age of the prices
price_file = all_cards_path if os.path.exists(all_cards_path) else ranked_path
price_date = datetime.date.fromtimestamp(os.path.getmtime(price_file)).isoformat()
report_intro = (f"{len(all_sets)} sets, ordered by their best top 10 average. "
                f"Prices downloaded {price_date}. "
                "Prices and links from Scryfall, booster contents from MTGJSON.")
write_text(report_md_path, build_markdown(all_sets, report_intro))
write_text(report_html_path, build_html(all_sets, report_intro))