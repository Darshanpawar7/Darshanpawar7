#!/usr/bin/env python3
"""Keep the README's open-source numbers in step with GitHub.

Counts the profile owner's pull requests that were merged into other people's
projects, then rewrites every "N merged PRs in M projects" phrase in README.md.

Rules:
- A project is a repository owner (organisation), so two repositories of the
  same organisation count once.
- A repository counts if it has at least MIN_STARS stars, or if another
  repository of the same organisation does. That leaves out class, team and
  personal repositories.
- If GitHub can't be read, or the new numbers are lower than the current ones
  (merged pull requests never disappear, so that means a bad read), the README
  is left as it is.
"""

import json
import os
import re
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

API = "https://api.github.com"
USER = os.environ.get("GITHUB_REPOSITORY_OWNER", "Darshanpawar7")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
README = "README.md"
MIN_STARS = 100
PHRASE = re.compile(r"(\d+) merged PRs in (\d+) projects")


def get_json(url):
    headers = {
        "User-Agent": "profile-readme-open-source-count",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    try:
        with urlopen(Request(url, headers=headers), timeout=30) as response:
            return json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError) as exc:
        raise RuntimeError(f"Could not fetch {url}: {exc}") from exc


def merged_pull_requests():
    query = quote(f"type:pr author:{USER} is:merged -user:{USER}")
    items, page = [], 1
    while True:
        batch = get_json(f"{API}/search/issues?q={query}&per_page=100&page={page}")
        if batch.get("incomplete_results"):
            raise RuntimeError("GitHub returned incomplete search results.")
        items.extend(batch.get("items", []))
        if len(items) >= batch.get("total_count", 0) or not batch.get("items"):
            return items
        page += 1


def is_established(repo_url):
    repo = get_json(repo_url)
    if repo["stargazers_count"] >= MIN_STARS:
        return True
    owner = repo["owner"]
    if owner["type"] != "Organization":
        return False
    query = quote(f"user:{owner['login']} stars:>={MIN_STARS}")
    found = get_json(f"{API}/search/repositories?q={query}&per_page=1")
    return found["total_count"] > 0


def count_contributions(items):
    established = {}
    merged, owners = 0, set()
    for item in items:
        repo_url = item["repository_url"]
        if repo_url not in established:
            established[repo_url] = is_established(repo_url)
        if not established[repo_url]:
            continue
        merged += 1
        owners.add(repo_url.rstrip("/").split("/")[-2].lower())
    return merged, len(owners)


def main():
    with open(README, encoding="utf-8") as handle:
        text = handle.read()
    current = PHRASE.search(text)
    if not current:
        print("No open-source phrase in README.md; nothing to update.")
        return 0

    try:
        merged, projects = count_contributions(merged_pull_requests())
    except (RuntimeError, KeyError, ValueError) as exc:
        print(f"Skipped the open-source count: {exc}", file=sys.stderr)
        return 0

    old_merged, old_projects = int(current.group(1)), int(current.group(2))
    if merged < old_merged or projects < old_projects:
        print(
            f"Skipped: GitHub gave {merged} PRs in {projects} projects, "
            f"below the README's {old_merged} in {old_projects}.",
            file=sys.stderr,
        )
        return 0

    updated = PHRASE.sub(f"{merged} merged PRs in {projects} projects", text)
    if updated == text:
        print(f"Open-source count unchanged: {merged} PRs in {projects} projects.")
        return 0
    with open(README, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(updated)
    print(f"README updated: {merged} merged PRs in {projects} projects.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
