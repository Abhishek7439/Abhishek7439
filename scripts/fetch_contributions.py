#!/usr/bin/env python3
"""
Scrape real daily contribution counts from GitHub's public, unauthenticated
contributions endpoint (the same fragment the profile page itself uses) and
write data/contributions.json with the raw days plus derived stats
(current streak, longest streak, best day, monthly totals).

No token, no auth, no GraphQL -- just the public HTML GitHub already serves.
Run by .github/workflows/update-profile-art.yml.
"""
import datetime
import json
import os
import re

import requests
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

USERNAME = os.environ.get("GH_PROFILE_USER", "Abhishek7439")
URL = f"https://github.com/users/{USERNAME}/contributions"
OUT_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "contributions.json")


def fetch_days():
    now = datetime.datetime.now(datetime.timezone.utc)
    with requests.Session() as session:
        retries = Retry(total=2, backoff_factor=1, status_forcelist=(500, 502, 503, 504))
        session.mount("https://", HTTPAdapter(max_retries=retries))
        response = session.get(URL, params={"_": int(now.timestamp())}, headers={
            "User-Agent": "profile-readme-bot/1.0",
            "Accept-Language": "en",
            "Cache-Control": "no-cache, no-store",
        }, timeout=20)
        response.raise_for_status()
        return parse_days(response.text)


def parse_days(html):
    soup = BeautifulSoup(html, "html.parser")
    cells = soup.select("td.ContributionCalendar-day")
    tooltips = {tip["for"]: tip.get_text(strip=True) for tip in soup.select("tool-tip[for]")}
    days = []
    for td in cells:
        date = td.get("data-date")
        if not date:
            continue
        text = tooltips.get(td.get("id"), "")
        match = re.match(r"^(No|[\d,]+) contributions?\b", text, re.I)
        level = td.get("data-level")
        if not match or level not in {"0", "1", "2", "3", "4"}:
            raise ValueError(f"GitHub returned an unreadable contribution cell for {date}")
        count = 0 if match[1].lower() == "no" else int(match[1].replace(",", ""))
        days.append({"date": date, "count": count, "level": int(level)})

    days.sort(key=lambda d: d["date"])
    dates = [datetime.date.fromisoformat(day["date"]) for day in days]
    if not dates or any((end - start).days != 1 for start, end in zip(dates, dates[1:])):
        raise ValueError("GitHub returned an incomplete contribution calendar")
    heading = soup.select_one("#js-contribution-activity-description")
    total = re.match(r"^(No|[\d,]+) contributions?\b", heading.get_text(" ", strip=True), re.I) if heading else None
    if total:
        expected = 0 if total[1].lower() == "no" else int(total[1].replace(",", ""))
        if sum(day["count"] for day in days) != expected:
            raise ValueError("GitHub's displayed total does not match the contribution cells")
    return days


def compute_current_streak(days):
    idx = len(days) - 1
    if days[idx]["count"] == 0:
        idx -= 1  # today isn't over yet -- don't break the streak on it
    streak = 0
    end_idx = idx
    while idx >= 0 and days[idx]["count"] > 0:
        streak += 1
        idx -= 1
    start_idx = idx + 1
    if streak == 0:
        return 0, None, None
    return streak, days[start_idx]["date"], days[end_idx]["date"]


def compute_longest_streak(days):
    longest = run = 0
    longest_start = longest_end = None
    run_start_idx = None
    for i, d in enumerate(days):
        if d["count"] > 0:
            if run == 0:
                run_start_idx = i
            run += 1
            if run > longest:
                longest = run
                longest_start = days[run_start_idx]["date"]
                longest_end = days[i]["date"]
        else:
            run = 0
    return longest, longest_start, longest_end


def build_data(days):
    total = sum(d["count"] for d in days)
    active_days = sum(1 for d in days if d["count"] > 0)
    best = max(days, key=lambda d: d["count"])
    cur_len, cur_start, cur_end = compute_current_streak(days)
    long_len, long_start, long_end = compute_longest_streak(days)

    monthly = {}
    for d in days:
        key = d["date"][:7]
        monthly[key] = monthly.get(key, 0) + d["count"]
    monthly_list = [{"month": k, "total": v} for k, v in sorted(monthly.items())]

    return {
        "username": USERNAME,
        "generated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "range": {"start": days[0]["date"], "end": days[-1]["date"]},
        "total_contributions": total,
        "active_days": active_days,
        "avg_per_active_day": round(total / active_days, 1) if active_days else 0,
        "current_streak": {"length": cur_len, "start": cur_start, "end": cur_end},
        "longest_streak": {"length": long_len, "start": long_start, "end": long_end},
        "best_day": {"date": best["date"], "count": best["count"]},
        "monthly": monthly_list,
        "days": days,
    }


def refresh_snapshot():
    days = fetch_days()
    if os.path.isfile(OUT_PATH):
        with open(OUT_PATH, encoding="utf-8") as snapshot:
            previous = json.load(snapshot)
        if previous.get("username") == USERNAME and previous.get("days") == days:
            print("GitHub contribution calendar is unchanged")
            return False
    data = build_data(days)
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    with open(OUT_PATH, "w") as f:
        json.dump(data, f, indent=2)
    print(f"wrote {OUT_PATH}: {data['total_contributions']} contributions, "
          f"current streak {data['current_streak']['length']}, "
          f"longest streak {data['longest_streak']['length']}")
    return True


if __name__ == "__main__":
    changed = refresh_snapshot()
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8") as stream:
            stream.write(f"changed={str(changed).lower()}\n")
