#!/usr/bin/env python3
"""Generate the profile's contribution SVG from GitHub's GraphQL calendar."""

import argparse
from collections import defaultdict
import datetime as dt
import json
import os
from pathlib import Path
import re
import sys
from tempfile import NamedTemporaryFile
import time
from xml.etree import ElementTree

from bs4 import BeautifulSoup
import requests

from render_readme_cards import render_calendar, render_calendar_cards

GRAPHQL_URL = "https://api.github.com/graphql"
DESTINATION = Path(__file__).resolve().parents[1] / "assets" / "contributions.svg"
QUERY = """
query ProfileCalendar($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    login
    contributionsCollection(from: $from, to: $to) {
      restrictedContributionsCount
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays { date contributionCount weekday contributionLevel }
        }
      }
    }
  }
}
"""
LEVELS = {level: i for i, level in enumerate((
    "NONE", "FIRST_QUARTILE", "SECOND_QUARTILE", "THIRD_QUARTILE", "FOURTH_QUARTILE",
))}
RETRY_HTTP = {408, 429, 500, 502, 503, 504}
RETRY_GRAPHQL = {"RATE_LIMITED", "INTERNAL", "SERVICE_UNAVAILABLE", "TIMEOUT"}
DENIED_GRAPHQL = {"FORBIDDEN", "INSUFFICIENT_SCOPES", "UNAUTHORIZED"}


class CalendarError(Exception):
    """A response could not safely be used for publication."""


class AccessDenied(CalendarError):
    """GitHub did not grant calendar access to the supplied credential."""


class InvalidCredential(AccessDenied):
    """GitHub rejected the credential itself."""


class TemporaryError(CalendarError):
    """A network or service failure may succeed on retry."""


def checked_response(response):
    status = response.status_code
    if status in RETRY_HTTP or (status == 403 and (
        response.headers.get("X-RateLimit-Remaining") == "0" or "Retry-After" in response.headers
    )):
        raise TemporaryError(f"GitHub returned HTTP {status}")
    if status == 401:
        raise InvalidCredential("GitHub returned HTTP 401")
    if status == 403:
        if "required" in response.headers.get("X-GitHub-SSO", "").lower():
            raise AccessDenied("GitHub returned HTTP 403 and requires organization SSO authorization")
        raise AccessDenied(f"GitHub returned HTTP {status}")
    if status != 200:
        raise CalendarError(f"GitHub returned HTTP {status}")
    return response


def retry(operation):
    for attempt in range(4):
        try:
            return operation()
        except (TemporaryError, requests.ConnectionError, requests.Timeout) as error:
            if attempt == 3:
                raise CalendarError(f"GitHub request failed after 4 attempts ({type(error).__name__})") from error
            time.sleep(2 ** attempt)


def nonnegative_int(value):
    return type(value) is int and value >= 0


def parse_calendar(payload, owner, first_day, last_day):
    if not isinstance(payload, dict):
        raise CalendarError("GraphQL returned an invalid response object")
    errors = payload.get("errors")
    if errors:
        if not isinstance(errors, list):
            raise CalendarError("GraphQL returned an invalid errors field")
        types = {str(error.get("type", "")).upper() for error in errors
                 if isinstance(error, dict)}
        if types and types <= RETRY_GRAPHQL:
            raise TemporaryError("GitHub GraphQL reported a transient error")
        if "UNAUTHORIZED" in types:
            raise InvalidCredential("GitHub GraphQL rejected the credential")
        if types & DENIED_GRAPHQL:
            raise AccessDenied("GitHub GraphQL denied calendar access")
        raise CalendarError("GitHub GraphQL returned errors; no graph was published")

    try:
        user = payload["data"]["user"]
        if user["login"].casefold() != owner.casefold():
            raise CalendarError("GitHub returned a calendar for a different account")
        collection = user["contributionsCollection"]
        restricted = collection["restrictedContributionsCount"]
        calendar = collection["contributionCalendar"]
        total = calendar["totalContributions"]
        if not nonnegative_int(total) or not nonnegative_int(restricted):
            raise CalendarError("GitHub returned an invalid contribution total")

        days = []
        for week in calendar["weeks"]:
            for day in week["contributionDays"]:
                date = dt.date.fromisoformat(day["date"])
                count = day["contributionCount"]
                weekday = day["weekday"]
                level = LEVELS[day["contributionLevel"]]
                if (day["date"] != date.isoformat() or not nonnegative_int(count)
                        or not nonnegative_int(weekday) or weekday != (date.weekday() + 1) % 7
                        or (count == 0) != (level == 0)):
                    raise CalendarError(f"Invalid GitHub calendar entry for {date}")
                days.append({"date": date.isoformat(), "count": count, "weekday": weekday, "level": level})
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        raise CalendarError("GitHub returned incomplete or malformed calendar fields") from error

    days.sort(key=lambda day: day["date"])
    dates = [dt.date.fromisoformat(day["date"]) for day in days]
    expected_dates = [first_day + dt.timedelta(days=i) for i in range(365)]
    if dates != expected_dates or dates[-1] != last_day:
        raise CalendarError("GitHub did not return every day of the requested 365-day UTC calendar")
    if sum(day["count"] for day in days) != total:
        raise CalendarError("GitHub's returned calendar total disagrees with its daily counts")
    return total, days, restricted


def graphql_calendar(owner, token, now):
    first_day = now.date() - dt.timedelta(days=364)
    start = dt.datetime.combine(first_day, dt.time.min, tzinfo=dt.timezone.utc)
    variables = {"login": owner, "from": start.isoformat(), "to": now.isoformat()}

    def request():
        response = checked_response(requests.post(
            GRAPHQL_URL,
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
            json={"query": QUERY, "variables": variables},
            timeout=(5, 20),
        ))
        try:
            payload = response.json()
        except ValueError as error:
            raise CalendarError("GitHub GraphQL did not return valid JSON") from error
        return parse_calendar(payload, owner, first_day, now.date())

    return retry(request)


def verify_public_calendar(owner, total, days):
    """Use the anonymous profile only as a privacy cross-check, never as the source."""
    url = f"https://github.com/users/{owner}/contributions"

    def request():
        response = checked_response(requests.get(
            url, params={"_": int(time.time())},
            headers={"Accept-Language": "en", "Cache-Control": "no-cache, no-store"},
            timeout=(5, 20),
        ))
        soup = BeautifulSoup(response.text, "html.parser")
        tips = {tip["for"]: tip.get_text(" ", strip=True) for tip in soup.select("tool-tip[for]")}
        counts = {}
        for cell in soup.select("td.ContributionCalendar-day[data-date][id]"):
            match = re.match(r"^(No|[\d,]+) contributions?\b", tips.get(cell["id"], ""), re.I)
            if not match or cell["data-date"] in counts:
                raise CalendarError("Could not validate the anonymous public contribution calendar")
            counts[cell["data-date"]] = 0 if match[1].lower() == "no" else int(match[1].replace(",", ""))
        public_range = {date: count for date, count in counts.items()
                        if days[0]["date"] <= date <= days[-1]["date"]}
        expected = {day["date"]: day["count"] for day in days}
        if public_range != expected or sum(public_range.values()) != total:
            raise TemporaryError("GraphQL counts could not be confirmed against the anonymous public calendar")

    try:
        retry(request)
    except CalendarError as error:
        raise CalendarError(
            "Could not confirm that GraphQL counts match the anonymous public calendar. "
            "The last good graph was kept. Check calendar visibility and try again."
        ) from error
    print("Verified all 365 dates and their counts against GitHub's anonymous public calendar.")


def fetch_calendar(owner):
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    read_token = os.environ.get("CONTRIBUTIONS_READ_TOKEN")
    token = read_token or os.environ.get("GITHUB_TOKEN")
    if not token:
        raise CalendarError("Set CONTRIBUTIONS_READ_TOKEN or provide a built-in GITHUB_TOKEN.")
    if not read_token:
        print("::warning::CONTRIBUTIONS_READ_TOKEN is unset. Using the built-in GITHUB_TOKEN for public-profile counts.")
    try:
        total, days, restricted = graphql_calendar(owner, token, now)
    except InvalidCredential as error:
        if read_token:
            raise CalendarError("CONTRIBUTIONS_READ_TOKEN is invalid or expired. Regenerate it and update the secret.") from error
        raise
    except AccessDenied as error:
        if read_token:
            raise CalendarError(f"CONTRIBUTIONS_READ_TOKEN cannot read the calendar. {error}. "
                                "Check the read:user scope and authorize organization SSO if required.") from error
        raise
    if read_token or restricted:
        verify_public_calendar(owner, total, days)
    if read_token:
        print("Fetched the calendar with CONTRIBUTIONS_READ_TOKEN.")
    return total, days


def render_data(owner, total, days):
    monthly = defaultdict(int)
    longest = {"length": 0, "start": None, "end": None}
    streak = 0
    for index, day in enumerate(days):
        monthly[day["date"][:7]] += day["count"]
        streak = streak + 1 if day["count"] else 0
        if streak > longest["length"]:
            longest = {"length": streak, "start": days[index - streak + 1]["date"], "end": day["date"]}
    # Preserve yesterday's current streak while today has no activity yet.
    current_days = days if days[-1]["count"] else days[:-1]
    current = 0
    for day in reversed(current_days):
        if not day["count"]:
            break
        current += 1
    active_days = sum(day["count"] > 0 for day in days)
    return {
        "username": owner,
        "total_contributions": total,
        "days": days,
        "range": {"start": days[0]["date"], "end": days[-1]["date"]},
        "active_days": active_days,
        "avg_per_active_day": round(total / active_days, 1) if active_days else 0,
        "monthly": [{"month": month, "total": count} for month, count in sorted(monthly.items())],
        "current_streak": {"length": current,
                           "start": current_days[-current]["date"] if current else None,
                           "end": current_days[-1]["date"] if current else None},
        "longest_streak": longest,
        "best_day": max(days, key=lambda day: day["count"]),
    }


def write_output(destination, content):
    if destination.is_file() and destination.read_bytes() == content:
        return

    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(dir=destination.parent, delete=False) as output:
            temporary = Path(output.name)
            output.write(content)
        os.replace(temporary, destination)
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)
    print(f"Wrote {destination}.")


def generate(owner, destination, snapshot=None, cards_dir=None):
    total, days = fetch_calendar(owner)
    data = render_data(owner, total, days)
    images = {destination: render_calendar(data).encode("utf-8")}
    if cards_dir:
        images.update({cards_dir / name: svg.encode("utf-8")
                       for name, svg in render_calendar_cards(data).items()})
    for content in images.values():
        ElementTree.fromstring(content)
    for path, content in images.items():
        write_output(path, content)
    if snapshot:
        write_output(snapshot, (json.dumps(data, indent=2) + "\n").encode("utf-8"))
    print(f"{owner}: {total:,} contributions across {days[0]['date']} to {days[-1]['date']} UTC.")
    for day in days[-3:]:
        print(f"{day['date']}: {day['count']:,}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", default=os.environ.get("GITHUB_REPOSITORY"))
    parser.add_argument("--output", type=Path, default=DESTINATION)
    parser.add_argument("--snapshot", type=Path, help="Write the fresh aggregate JSON for other renderers.")
    parser.add_argument("--cards-dir", type=Path, help="Write standalone light and dark contribution cards.")
    args = parser.parse_args()
    repo = args.repository.split("/") if args.repository else []
    if (len(repo) != 2 or not re.fullmatch(r"[A-Za-z0-9-]+", repo[0])
            or repo[0].casefold() != repo[1].casefold()):
        parser.error("Pass the profile repository as --repository OWNER/OWNER (or set GITHUB_REPOSITORY).")
    try:
        generate(repo[0], args.output, args.snapshot, args.cards_dir)
    except (CalendarError, requests.RequestException, ElementTree.ParseError, OSError) as error:
        print(f"Contribution refresh failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
