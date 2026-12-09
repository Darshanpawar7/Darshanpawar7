#!/usr/bin/env python3
"""Generate the profile's local GitHub statistics SVG cards."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from html import escape
import json
import os
import re
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

API = "https://api.github.com"
USER = os.environ.get("GITHUB_REPOSITORY_OWNER", "Darshanpawar7")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
TODAY = datetime.now(timezone.utc).date()
DARK = "#0d1117"
BORDER = "#30363d"
TEXT = "#e6edf3"
MUTED = "#8b949e"
ACCENT = "#58a6ff"

LANGUAGE_COLORS = {
    "Python": "#3572A5", "TypeScript": "#3178c6", "JavaScript": "#f1e05a",
    "HTML": "#e34c26", "CSS": "#563d7c", "Java": "#b07219",
    "C": "#555555", "C++": "#f34b7d", "C#": "#178600", "Go": "#00ADD8",
    "Rust": "#dea584", "Dart": "#00B4AB", "Kotlin": "#A97BFF",
    "Swift": "#F05138", "Shell": "#89e051", "Jupyter Notebook": "#DA5B0B",
    "Vue": "#41b883", "Svelte": "#ff3e00", "PHP": "#4F5D95",
}


def read_url(url, *, api=False):
    headers = {"User-Agent": "profile-readme-stats-generator"}
    if api:
        headers["Accept"] = "application/vnd.github+json"
        headers["X-GitHub-Api-Version"] = "2022-11-28"
        if TOKEN:
            headers["Authorization"] = f"Bearer {TOKEN}"
    request = Request(url, headers=headers)
    try:
        with urlopen(request, timeout=30) as response:
            return response.read()
    except (HTTPError, URLError) as exc:
        raise RuntimeError(f"Could not fetch {url}: {exc}") from exc


def get_json(url):
    return json.loads(read_url(url, api=True).decode("utf-8"))


def public_repositories():
    repos = []
    page = 1
    while True:
        url = (
            f"{API}/users/{quote(USER)}/repos"
            f"?per_page=100&type=owner&sort=updated&page={page}"
        )
        batch = get_json(url)
        if not isinstance(batch, list):
            raise RuntimeError("GitHub did not return the repository list.")
        repos.extend(repo for repo in batch if not repo.get("private", True))
        if len(batch) < 100:
            break
        page += 1
    return repos


def language_totals(repos):
    """Share of each language across the owner's own public repositories.

    Forks are left out, since their code is other people's. Each repository
    counts equally, split by its languages, so one huge repository (such as one
    full of generated HTML) can't drown out the rest.
    """
    def fetch(repo):
        full_name = repo.get("full_name")
        if not full_name:
            return {}
        return get_json(f"{API}/repos/{full_name}/languages")

    own = [repo for repo in repos if not repo.get("fork")]
    totals = {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        for languages in pool.map(fetch, own):
            if not isinstance(languages, dict):
                continue
            size = sum(int(byte_count) for byte_count in languages.values())
            if not size:
                continue
            for name, byte_count in languages.items():
                totals[name] = totals.get(name, 0) + int(byte_count) / size
    return totals


def contribution_days():
    if not TOKEN:
        raise RuntimeError("GITHUB_TOKEN is required to read the public contribution calendar.")
    start = TODAY - timedelta(days=365)
    query = """
    query ContributionCalendar($login: String!, $from: DateTime!, $to: DateTime!) {
      user(login: $login) {
        contributionsCollection(from: $from, to: $to) {
          contributionCalendar {
            weeks {
              contributionDays {
                date
                contributionCount
              }
            }
          }
        }
      }
    }
    """
    variables = {
        "login": USER,
        "from": f"{start.isoformat()}T00:00:00Z",
        "to": f"{TODAY.isoformat()}T23:59:59Z",
    }
    payload = json.dumps({"query": query, "variables": variables}).encode("utf-8")
    request = Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"Bearer {TOKEN}",
            "Content-Type": "application/json",
            "User-Agent": "profile-readme-stats-generator",
        },
    )
    try:
        with urlopen(request, timeout=30) as response:
            result = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError) as exc:
        raise RuntimeError(f"Could not fetch the GitHub contribution calendar: {exc}") from exc
    if result.get("errors"):
        raise RuntimeError(f"GitHub GraphQL rejected the contribution query: {result['errors']}")
    user = (result.get("data") or {}).get("user")
    if not user:
        raise RuntimeError(f"GitHub returned no contribution data for {USER}.")
    weeks = user["contributionsCollection"]["contributionCalendar"]["weeks"]
    days = []
    for week in weeks:
        for day in week["contributionDays"]:
            days.append((day["date"], int(day["contributionCount"])))
    days.sort()
    if not days:
        raise RuntimeError("GitHub returned an empty contribution calendar.")
    return days

def streak_values(days):
    counts = [count for _, count in days]
    longest = run = 0
    for count in counts:
        run = run + 1 if count else 0
        longest = max(longest, run)

    end = len(counts) - 1
    if end >= 0 and counts[end] == 0:
        end -= 1
    current = 0
    while end >= 0 and counts[end] > 0:
        current += 1
        end -= 1
    return sum(counts), current, longest


FONT = "'Segoe UI', Ubuntu, 'Helvetica Neue', Helvetica, Arial, sans-serif"
TILE = "#161b22"
TILE_BORDER = "#21262d"
ACCENT_2 = "#a371f7"
FLAME = "#ffa657"
HALF_WIDTH = 420
FULL_WIDTH = 860
PAD = 28

STYLE = f"""<style>
  text {{ font-family: {FONT}; }}
  .title {{ font-size: 17px; font-weight: 700; }}
  .label {{ font-size: 10.5px; font-weight: 600; fill: {MUTED}; letter-spacing: 0.6px; }}
  .value {{ font-size: 22px; font-weight: 700; fill: {TEXT}; }}
  .name {{ font-size: 12.5px; fill: {TEXT}; }}
  .pct {{ font-size: 12px; fill: {MUTED}; }}
  .small {{ font-size: 10.5px; fill: {MUTED}; }}
  .big {{ font-size: 30px; font-weight: 700; fill: {TEXT}; }}
  .caption {{ font-size: 13px; font-weight: 600; fill: {TEXT}; }}
  .fade {{ animation: fade 0.7s ease-out both; }}
  @keyframes fade {{ from {{ opacity: 0; }} to {{ opacity: 1; }} }}
  @media (prefers-reduced-motion: reduce) {{ .fade {{ animation: none; }} }}
</style>"""

# Small line icons drawn in a 16x16 box.
ICONS = {
    "repo": '<rect x="3" y="1.5" width="10" height="13" rx="1.6"/><path d="M3 11.2h10M6 1.5v9.7"/>',
    "star": '<path d="M8 1.4l1.9 3.9 4.3.6-3.1 3 .7 4.3L8 11.2l-3.8 2 .7-4.3-3.1-3 4.3-.6z" stroke-linejoin="round"/>',
    "fork": '<circle cx="4" cy="3.2" r="1.8"/><circle cx="12" cy="3.2" r="1.8"/><circle cx="8" cy="12.8" r="1.8"/>'
            '<path d="M4 5v1.4a2 2 0 0 0 2 2h4a2 2 0 0 0 2-2V5M8 8.4V11"/>',
    "people": '<circle cx="6" cy="5" r="2.6"/><path d="M1.6 14.2c.4-2.6 2.2-4.2 4.4-4.2s4 1.6 4.4 4.2"/>'
              '<circle cx="11.6" cy="5.6" r="2"/><path d="M11.4 9.9c1.8.2 3 1.6 3.2 3.6"/>',
    "calendar": '<rect x="2" y="3" width="12" height="11" rx="1.8"/><path d="M2 6.6h12M5.2 1.6v2.8M10.8 1.6v2.8"/>',
    "trophy": '<path d="M5 2h6v3.6a3 3 0 0 1-6 0zM5 3.2H2.8v.9A2.2 2.2 0 0 0 5 6.3M11 3.2h2.2v.9A2.2 2.2 0 0 1 11 6.3'
              'M8 8.6v2.6M5.4 14h5.2M6.4 11.2h3.2V14H6.4z" stroke-linejoin="round"/>',
}
FLAME_PATH = ("M8 1.2c.7 2.3 2 3.5 3.2 4.8 1 1.1 1.8 2.4 1.8 4a5 5 0 0 1-10 0c0-1.7.8-3 2-3.9"
              ".2 1.2.8 2 1.7 2.3-.4-2.5.3-5 1.3-7.2z")


def icon(name, cx, cy, color=ACCENT, scale=1.0):
    x, y = cx - 8 * scale, cy - 8 * scale
    return (f'<g transform="translate({x:.1f} {y:.1f}) scale({scale})" fill="none" stroke="{color}" '
            f'stroke-width="1.4" stroke-linecap="round">{ICONS[name]}</g>')


def nice_date(day):
    return f"{day.day} {day:%b %Y}"


def plural_days(count):
    return "day" if count == 1 else "days"


def card_open(width, height, title, description):
    return [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" '
        'role="img" aria-labelledby="title desc">',
        f'<title id="title">{escape(title)}</title>',
        f'<desc id="desc">{escape(description)}</desc>',
        "<defs>",
        '<linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0" stop-color="#161b22"/><stop offset="1" stop-color="#0d1117"/></linearGradient>',
        f'<linearGradient id="accent" x1="0" y1="0" x2="1" y2="0">'
        f'<stop offset="0" stop-color="{ACCENT}"/><stop offset="1" stop-color="{ACCENT_2}"/></linearGradient>',
        f'<clipPath id="card"><rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="16"/></clipPath>',
        "</defs>",
        STYLE,
        f'<rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="16" fill="url(#bg)" stroke="{BORDER}"/>',
        f'<rect x="0" y="0" width="{width}" height="3" fill="url(#accent)" clip-path="url(#card)"/>',
        f'<text x="{PAD}" y="42" class="title" fill="url(#accent)">{escape(title)}</text>',
        f'<text x="{width - PAD}" y="42" text-anchor="end" class="small">Updated {nice_date(TODAY)}</text>',
    ]


def card_close(lines):
    lines.append("</svg>")
    return "\n".join(lines) + "\n"


def format_number(value):
    return f"{value:,}"


def stats_svg(profile, repos):
    stars = sum(int(repo.get("stargazers_count", 0)) for repo in repos)
    forks = sum(int(repo.get("forks_count", 0)) for repo in repos)
    values = [
        ("repo", "PUBLIC REPOS", format_number(len(repos))),
        ("star", "STARS EARNED", format_number(stars)),
        ("fork", "FORKS", format_number(forks)),
        ("people", "FOLLOWERS", format_number(int(profile.get("followers", 0)))),
    ]
    height, gap = 214, 12
    tile_w, tile_h = (HALF_WIDTH - 2 * PAD - gap) / 2, 60
    lines = card_open(HALF_WIDTH, height, "GitHub Stats", "Public repository, star, fork and follower totals.")
    for index, (name, label, value) in enumerate(values):
        x = PAD + (index % 2) * (tile_w + gap)
        y = 64 + (index // 2) * (tile_h + gap)
        delay = 0.1 + index * 0.12
        lines.append(f'<g class="fade" style="animation-delay:{delay:.2f}s">')
        lines.append(f'<rect x="{x:.1f}" y="{y}" width="{tile_w:.1f}" height="{tile_h}" rx="11" fill="{TILE}" stroke="{TILE_BORDER}"/>')
        lines.append(f'<circle cx="{x + 30:.1f}" cy="{y + 30}" r="16" fill="{ACCENT}" fill-opacity="0.12"/>')
        lines.append(icon(name, x + 30, y + 30))
        lines.append(f'<text x="{x + 56:.1f}" y="{y + 25}" class="label">{escape(label)}</text>')
        lines.append(f'<text x="{x + 56:.1f}" y="{y + 48}" class="value">{escape(value)}</text>')
        lines.append("</g>")
    return card_close(lines)


def languages_svg(languages):
    ranked = sorted(languages.items(), key=lambda item: item[1], reverse=True)[:6]
    total = sum(languages.values())
    height = 214
    lines = card_open(HALF_WIDTH, height, "Top Languages",
                      "Language share across own public repositories (forks excluded, each repository weighted equally).")
    if not ranked or total == 0:
        lines.append(f'<text x="{HALF_WIDTH / 2}" y="120" text-anchor="middle" class="pct">No public language data found</text>')
        return card_close(lines)

    bar_x, bar_y, bar_w, bar_h = PAD, 66, HALF_WIDTH - 2 * PAD, 10
    lines.append(f'<clipPath id="bar"><rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="5"/></clipPath>')
    lines.append(f'<g clip-path="url(#bar)" class="fade" style="animation-delay:0.1s">')
    lines.append(f'<rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" fill="{BORDER}"/>')
    cursor = bar_x
    for name, size in ranked:
        width = bar_w * size / total
        color = LANGUAGE_COLORS.get(name, MUTED)
        lines.append(f'<rect x="{cursor:.2f}" y="{bar_y}" width="{width:.2f}" height="{bar_h}" fill="{color}"/>')
        cursor += width
        lines.append(f'<rect x="{cursor - 1:.2f}" y="{bar_y}" width="1.5" height="{bar_h}" fill="#0d1117"/>')
    lines.append("</g>")

    column_w = (bar_w - 24) / 2
    for index, (name, size) in enumerate(ranked):
        x = PAD + (index % 2) * (column_w + 24)
        y = 112 + (index // 2) * 34
        color = LANGUAGE_COLORS.get(name, MUTED)
        delay = 0.25 + index * 0.08
        lines.append(f'<g class="fade" style="animation-delay:{delay:.2f}s">')
        lines.append(f'<circle cx="{x + 5}" cy="{y - 4}" r="5" fill="{color}"/>')
        lines.append(f'<text x="{x + 18}" y="{y}" class="name">{escape(name)}</text>')
        lines.append(f'<text x="{x + column_w:.1f}" y="{y}" text-anchor="end" class="pct">{size * 100 / total:.1f}%</text>')
        lines.append("</g>")
    return card_close(lines)


def weekly_totals(days):
    counts = [count for _, count in days]
    return [sum(counts[i:i + 7]) for i in range(0, len(counts), 7)]


def sparkline(days, x0, y_top, width, height):
    weeks = weekly_totals(days)
    if len(weeks) < 2:
        return []
    peak = max(weeks) or 1
    step = width / (len(weeks) - 1)
    points = [(x0 + i * step, y_top + height - height * value / peak) for i, value in enumerate(weeks)]
    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
    area = f"{x0:.1f},{y_top + height:.1f} {line} {x0 + width:.1f},{y_top + height:.1f}"
    return [
        '<linearGradient id="area" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0" stop-color="{ACCENT}" stop-opacity="0.35"/>'
        f'<stop offset="1" stop-color="{ACCENT}" stop-opacity="0"/></linearGradient>',
        '<g class="fade" style="animation-delay:0.5s">',
        f'<polygon points="{area}" fill="url(#area)"/>',
        f'<polyline points="{line}" fill="none" stroke="url(#accent)" stroke-width="1.8" stroke-linejoin="round"/>',
        f'<text x="{x0}" y="{y_top + height + 16}" class="small">12 months ago</text>',
        f'<text x="{x0 + width}" y="{y_top + height + 16}" text-anchor="end" class="small">This week</text>',
        "</g>",
    ]


def streak_svg(days):
    total, current, longest = streak_values(days)
    height = 268
    lines = card_open(FULL_WIDTH, height, "Contribution Streak",
                      "Public contributions and consecutive contribution days in the last year.")
    third = FULL_WIDTH / 3
    left, middle, right = third / 2, FULL_WIDTH / 2, FULL_WIDTH - third / 2
    for x in (third, 2 * third):
        lines.append(f'<line x1="{x:.1f}" y1="72" x2="{x:.1f}" y2="168" stroke="{TILE_BORDER}"/>')

    lines.append('<g class="fade" style="animation-delay:0.1s">')
    lines.append(icon("calendar", left, 80, ACCENT, 1.1))
    lines.append(f'<text x="{left:.1f}" y="130" text-anchor="middle" class="big">{format_number(total)}</text>')
    lines.append(f'<text x="{left:.1f}" y="154" text-anchor="middle" class="caption">Total Contributions</text>')
    lines.append(f'<text x="{left:.1f}" y="172" text-anchor="middle" class="small">Last 12 months</text>')
    lines.append("</g>")

    lines.append('<g class="fade" style="animation-delay:0.25s">')
    lines.append(f'<circle cx="{middle:.1f}" cy="112" r="40" fill="none" stroke="url(#accent)" stroke-width="5"/>')
    lines.append(f'<circle cx="{middle:.1f}" cy="72" r="13" fill="#141a22"/>')
    lines.append(f'<g transform="translate({middle - 9:.1f} 62) scale(1.15)"><path d="{FLAME_PATH}" fill="{FLAME}"/></g>')
    lines.append(f'<text x="{middle:.1f}" y="123" text-anchor="middle" class="big">{current}</text>')
    lines.append(f'<text x="{middle:.1f}" y="176" text-anchor="middle" class="caption" fill="{FLAME}" '
                 f'style="fill:{FLAME}">Current Streak</text>')
    lines.append(f'<text x="{middle:.1f}" y="194" text-anchor="middle" class="small">'
                 f'{plural_days(current)} in a row</text>')
    lines.append("</g>")

    lines.append('<g class="fade" style="animation-delay:0.4s">')
    lines.append(icon("trophy", right, 80, ACCENT_2, 1.1))
    lines.append(f'<text x="{right:.1f}" y="130" text-anchor="middle" class="big">{longest}</text>')
    lines.append(f'<text x="{right:.1f}" y="154" text-anchor="middle" class="caption">Longest Streak</text>')
    lines.append(f'<text x="{right:.1f}" y="172" text-anchor="middle" class="small">'
                 f'{plural_days(longest)} · last 12 months</text>')
    lines.append("</g>")

    lines.extend(sparkline(days, PAD, 208, FULL_WIDTH - 2 * PAD, 34))
    return card_close(lines)


def main():
    profile = get_json(f"{API}/users/{quote(USER)}")
    repos = public_repositories()
    languages = language_totals(repos)
    days = contribution_days()

    os.makedirs("assets", exist_ok=True)
    outputs = {
        "assets/github-stats.svg": stats_svg(profile, repos),
        "assets/top-languages.svg": languages_svg(languages),
        "assets/github-streak.svg": streak_svg(days),
    }
    for path, content in outputs.items():
        with open(path, "w", encoding="utf-8", newline="\n") as svg:
            svg.write(content)
        print(f"Generated {path}")


if __name__ == "__main__":
    main()
