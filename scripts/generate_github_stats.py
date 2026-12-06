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
TEXT = "#c9d1d9"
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
    def fetch(repo):
        full_name = repo.get("full_name")
        if not full_name:
            return {}
        return get_json(f"{API}/repos/{full_name}/languages")

    totals = {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        for languages in pool.map(fetch, repos):
            if isinstance(languages, dict):
                for name, byte_count in languages.items():
                    totals[name] = totals.get(name, 0) + int(byte_count)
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


def svg_open(title, description, height):
    return [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="500" height="{height}" viewBox="0 0 500 {height}" role="img" aria-labelledby="title desc">',
        f"<title id=\"title\">{escape(title)}</title>",
        f"<desc id=\"desc\">{escape(description)}</desc>",
        f'<rect x="1" y="1" width="498" height="{height - 2}" rx="14" fill="{DARK}" stroke="{BORDER}" stroke-width="2"/>',
        f'<text x="28" y="39" fill="{ACCENT}" font-family="Segoe UI, Arial, sans-serif" font-size="18" font-weight="700">{escape(title)}</text>',
        '<line x1="28" y1="54" x2="472" y2="54" stroke="#30363d"/>',
    ]


def svg_close(lines):
    lines.append("</svg>")
    return "\n".join(lines) + "\n"


def format_number(value):
    return f"{value:,}"


def stats_svg(profile, repos):
    stars = sum(int(repo.get("stargazers_count", 0)) for repo in repos)
    forks = sum(int(repo.get("forks_count", 0)) for repo in repos)
    values = [
        ("PUBLIC REPOSITORIES", format_number(len(repos))),
        ("STARS EARNED", format_number(stars)),
        ("FORKS", format_number(forks)),
        ("FOLLOWERS", format_number(int(profile.get("followers", 0)))),
    ]
    lines = svg_open("GitHub Stats", "Public repository, star, fork, and follower totals.", 190)
    for index, (label, value) in enumerate(values):
        column = index % 2
        row = index // 2
        x = 30 + column * 230
        y = 87 + row * 49
        lines.append(f'<text x="{x}" y="{y}" fill="{MUTED}" font-family="Segoe UI, Arial, sans-serif" font-size="11" font-weight="600">{escape(label)}</text>')
        lines.append(f'<text x="{x}" y="{y + 25}" fill="{TEXT}" font-family="Segoe UI, Arial, sans-serif" font-size="21" font-weight="700">{escape(value)}</text>')
    lines.append(f'<text x="470" y="174" text-anchor="end" fill="{MUTED}" font-family="Segoe UI, Arial, sans-serif" font-size="10">Updated {TODAY.isoformat()} UTC</text>')
    return svg_close(lines)


def languages_svg(languages):
    ranked = sorted(languages.items(), key=lambda item: item[1], reverse=True)[:6]
    total = sum(languages.values())
    lines = svg_open("Top Languages", "Most used programming languages across public repositories.", 250)
    if not ranked or total == 0:
        lines.append(f'<text x="250" y="125" text-anchor="middle" fill="{MUTED}" font-family="Segoe UI, Arial, sans-serif" font-size="14">No public language data found</text>')
    else:
        for index, (name, size) in enumerate(ranked):
            y = 78 + index * 27
            percent = size * 100 / total
            color = LANGUAGE_COLORS.get(name, "#8b949e")
            bar_width = max(3, 300 * percent / 100)
            lines.append(f'<text x="30" y="{y}" fill="{TEXT}" font-family="Segoe UI, Arial, sans-serif" font-size="12">{escape(name)}</text>')
            lines.append(f'<rect x="145" y="{y - 10}" width="300" height="8" rx="4" fill="#21262d"/>')
            lines.append(f'<rect x="145" y="{y - 10}" width="{bar_width:.1f}" height="8" rx="4" fill="{color}"/>')
            lines.append(f'<text x="470" y="{y}" text-anchor="end" fill="{MUTED}" font-family="Segoe UI, Arial, sans-serif" font-size="11">{percent:.1f}%</text>')
    lines.append(f'<text x="470" y="235" text-anchor="end" fill="{MUTED}" font-family="Segoe UI, Arial, sans-serif" font-size="10">Across public repositories · {TODAY.isoformat()}</text>')
    return svg_close(lines)


def streak_svg(days):
    total, current, longest = streak_values(days)
    values = [
        ("CONTRIBUTIONS (1 YEAR)", format_number(total)),
        ("CURRENT STREAK", f"{current} days"),
        ("LONGEST STREAK (1 YEAR)", f"{longest} days"),
    ]
    lines = svg_open("GitHub Streak", "Public contributions and consecutive contribution days in the last year.", 180)
    for index, (label, value) in enumerate(values):
        x = 30 + index * 155
        lines.append(f'<text x="{x}" y="91" fill="{MUTED}" font-family="Segoe UI, Arial, sans-serif" font-size="10" font-weight="600">{escape(label)}</text>')
        lines.append(f'<text x="{x}" y="125" fill="{TEXT}" font-family="Segoe UI, Arial, sans-serif" font-size="20" font-weight="700">{escape(value)}</text>')
    lines.append(f'<text x="470" y="163" text-anchor="end" fill="{MUTED}" font-family="Segoe UI, Arial, sans-serif" font-size="10">Public activity · Updated {TODAY.isoformat()} UTC</text>')
    return svg_close(lines)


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
