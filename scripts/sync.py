"""Fetch public GitHub metadata and regenerate both profile translations."""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import subprocess
from urllib.parse import urlencode

from render import render

ROOT = Path(__file__).resolve().parents[1]
LOGIN = "YangYuS8"
CST = timezone(timedelta(hours=8))
SECOND = timedelta(seconds=1)

PULLS = """
query($q: String!, $after: String) {
  search(query: $q, type: ISSUE, first: 100, after: $after) {
    issueCount pageInfo { hasNextPage endCursor }
    nodes {
      ... on PullRequest {
        id author { login } merged mergedAt
        repository { id visibility owner { login } primaryLanguage { name } }
      }
    }
  }
}"""
REPOS = """
query($after: String) {
  user(login: "YangYuS8") {
    repositories(first: 100, after: $after, ownerAffiliations: OWNER,
                 privacy: PUBLIC, isFork: false) {
      totalCount pageInfo { hasNextPage endCursor }
      nodes { id owner { login } visibility isFork stargazerCount }
    }
  }
}"""


def require(ok, message):
    if not ok:
        raise ValueError(message)


def request(query, **variables):
    args = ["gh", "api", "graphql", "-f", "query=" + query]
    for key, value in variables.items():
        args += ["-f", f"{key}={value}"]
    response = subprocess.run(args, stdout=subprocess.PIPE, timeout=60, check=True)
    result = json.loads(response.stdout)
    require(not result.get("errors"), "GraphQL returned partial data")
    return result["data"]


def period(now):
    stop = now.astimezone(CST).replace(hour=0, minute=0, second=0, microsecond=0)
    return stop.replace(month=1, day=1), stop


def search(start, stop):
    def utc(dt):
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    dates = f"{utc(start)}..{utc(stop - SECOND)}" if start < stop else f">={utc(start)}"
    return (f"is:public is:pr author:{LOGIN} is:merged merged:{dates} "
            "-author:app/copilot-swe-agent")


def pages(query, **variables):
    expected, cursors, records = None, set(), {}
    while True:
        data = request(query, **variables)
        if query == PULLS:
            connection = data["search"]
            count = connection["issueCount"]
        else:
            connection = data["user"]["repositories"]
            count = connection["totalCount"]
        require(type(count) is int and count >= 0, "Invalid GitHub total")
        if expected is None:
            expected = count
            if query == PULLS and count >= 1000:
                return count  # Split before GitHub's search window truncates results.
        require(count == expected, "GitHub total changed during pagination")
        nodes = connection["nodes"]
        require(isinstance(nodes, list), "Missing page")
        for item in nodes:
            key = item["id"]
            require(key and key not in records, "Missing or repeated node in GitHub pages")
            records[key] = item
        info = connection["pageInfo"]
        if info["hasNextPage"] is False:
            require(len(records) == count, f"Expected {count} nodes, got {len(records)}")
            return records
        cursor = info["endCursor"]
        require(info["hasNextPage"] is True and nodes and cursor and cursor not in cursors
                and len(records) < count, "Invalid pagination cursor")
        cursors.add(cursor)
        variables["after"] = cursor


def window(start, stop):
    if start == stop:
        return {}
    records = pages(PULLS, q=search(start, stop))
    if isinstance(records, int):
        half = (stop - start) // SECOND // 2
        require(half, "GitHub search limit reached within one second")
        mid = start + half * SECOND
        left, right = window(start, mid), window(mid, stop)
        require(left.keys().isdisjoint(right), "Duplicate PR across search windows")
        require(len(left) + len(right) == records, "Incomplete split search")
        return left | right
    return records


def pulls(start, stop):
    valid = {}
    for key, pr in window(start, stop).items():
        author = pr["author"]["login"]
        require(author, "Missing PR author")
        if author != LOGIN:  # GitHub can attribute an app's PR to the requester.
            continue
        merged = datetime.fromisoformat(pr["mergedAt"].replace("Z", "+00:00"))
        repo = pr["repository"]
        require(pr["merged"] is True and start <= merged < stop, "Unexpected merge date or state")
        require(repo["visibility"] == "PUBLIC" and repo["id"] and repo["owner"]["login"],
                "Invalid public repository metadata")
        valid[key] = (merged, repo)
    return valid


def collect(start, stop):
    repos = pages(REPOS)
    require(repos, "No public source repositories visible to this token")
    stars = 0
    for repo in repos.values():
        n = repo["stargazerCount"]
        require(repo["owner"]["login"] == LOGIN and repo["visibility"] == "PUBLIC"
                and repo["isFork"] is False and type(n) is int and n >= 0, "Invalid star data")
        stars += n

    records = pulls(start, stop)
    languages, seen = defaultdict(int), set()
    ordered = []
    for key, (_, repo) in sorted(records.items(), key=lambda item: (item[1][0], item[0])):
        seen.add(repo["id"])
        own = repo["owner"]["login"] == LOGIN
        primary = repo["primaryLanguage"]
        language = None if primary is None else primary["name"]
        if primary is not None:
            require(isinstance(language, str) and language.isprintable() and language,
                    "Invalid language name")
            languages[language] += 1
        ordered.append((language, "o" if own else "x"))
    top = sorted(languages, key=lambda lang: (-languages[lang], lang))[:7]
    rows = {lang: "" for lang in top}
    for language, mark in ordered:
        group = language if language in top else ""
        rows[group] = rows.get(group, "") + mark
    require(sum(map(len, rows.values())) == len(records), "Incorrect chart total")
    return dict(year=start.year, pulls=len(records), repositories=len(seen),
                stars=stars, sources=len(repos), rows=[[k, v] for k, v in rows.items()])


def generate(now, root=ROOT):
    start, stop = period(now)
    data = collect(start, stop)
    print(f"Before {stop.date()} UTC+8: {data['pulls']} merged PRs in "
          f"{data['repositories']} repos, {data['stars']} stars across {data['sources']} sources")
    state = root / "assets/data.json"
    if state.exists():
        old = json.loads(state.read_text(encoding="utf-8"))
        cutoff = datetime.fromisoformat(old.pop("before"))
        require(stop >= cutoff, "Refusing to go backwards")
        require(not old["stars"] or data["stars"], "Unexpected loss of all stars")
        if old["year"] == data["year"]:
            require(not old["pulls"] or data["pulls"], "Unexpected loss of all PRs")
        # Preserve the displayed snapshot date and search link on uneventful days.
        if old == data and (start == cutoff) == (start == stop):
            stop = cutoff
    data["before"] = stop.isoformat()
    params = urlencode(dict(q=search(start, stop), type="pullrequests"))
    outputs = render(data, start, stop, "https://github.com/search?" + params)
    outputs["assets/data.json"] = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    for name, content in outputs.items():
        (root / name).write_bytes(content.encode("utf-8"))


if __name__ == "__main__":
    generate(datetime.now(CST))
