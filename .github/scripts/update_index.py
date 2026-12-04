#!/usr/bin/env python3
"""Regenerate the project list in index.md.

Lists the owner's public, non-fork, non-archived repos with Pages enabled that are served
under this site's domain. The Pages config API needs more access than the
workflow token has for other repos, so each candidate is probed over HTTP
instead: a repo with its own custom domain redirects away from this one.
"""

import json
import os
import re
import sys
import urllib.error
import urllib.request

DOMAIN = "projects.mnot.net"
START = "<!-- repos:start -->"
END = "<!-- repos:end -->"
INDEX = "index.md"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        return None


def api(url: str) -> tuple[list[dict], str | None]:
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json"})
    if token := os.environ.get("GITHUB_TOKEN"):
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=30) as resp:
        link = resp.headers.get("Link", "")
        next_url = re.search(r'<([^>]+)>;\s*rel="next"', link)
        return json.load(resp), next_url.group(1) if next_url else None


def pages_repos(owner: str) -> list[dict]:
    repos: list[dict] = []
    url: str | None = f"https://api.github.com/users/{owner}/repos?per_page=100"
    while url:
        page, url = api(url)
        repos.extend(page)
    return [
        r
        for r in repos
        if r["has_pages"]
        and not r["fork"]
        and not r["archived"]
        and r["name"] != f"{owner}.github.io"
    ]


def served_here(name: str) -> bool:
    opener = urllib.request.build_opener(NoRedirect)
    try:
        with opener.open(f"https://{DOMAIN}/{name}/", timeout=30) as resp:
            return bool(resp.status == 200)
    except urllib.error.HTTPError as e:
        if e.code in (301, 302, 404):
            return False
        raise


def escape(text: str) -> str:
    for ch, esc in (("<", "&lt;"), (">", "&gt;"), ("[", r"\["), ("]", r"\]")):
        text = text.replace(ch, esc)
    return text


def split_description(repo: dict) -> tuple[str, str]:
    """Link text (up to the first ':' or '--', else the name) and what follows it."""
    desc = (repo["description"] or "").strip()
    head, tail = desc, ""
    if (sep := re.search(r"\s*(:|--)", desc)) and sep.start() > 0:
        head, tail = desc[: sep.start()], desc[sep.start() :]
    return head or repo["name"], tail


def entry(repo: dict) -> str:
    head, tail = split_description(repo)
    return f"* [{escape(head)}]({repo['name']}/){escape(tail)}"


def main() -> int:
    owner = os.environ.get("GITHUB_REPOSITORY_OWNER") or "mnot"
    repos = sorted(pages_repos(owner), key=lambda r: split_description(r)[0].lower())
    lines = [entry(r) for r in repos if served_here(r["name"])]
    if not lines:
        print("No repos found; refusing to empty the list", file=sys.stderr)
        return 1

    text = open(INDEX, encoding="utf-8").read()
    pattern = re.compile(re.escape(START) + r".*?" + re.escape(END), re.DOTALL)
    if not pattern.search(text):
        print(f"Markers not found in {INDEX}", file=sys.stderr)
        return 1
    block = "\n".join([START, *lines, END])
    new = pattern.sub(lambda _: block, text)
    if new != text:
        with open(INDEX, "w", encoding="utf-8") as f:
            f.write(new)
    return 0


if __name__ == "__main__":
    sys.exit(main())
