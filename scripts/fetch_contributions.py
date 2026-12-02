#!/usr/bin/env python3
"""Generate the profile's contribution SVG from GitHub's GraphQL calendar."""

import argparse
from collections import defaultdict
import datetime as dt
import os
from pathlib import Path
import re
import sys
from tempfile import NamedTemporaryFile
import time
from xml.etree import ElementTree

from bs4 import BeautifulSoup
import requests

from render_readme_cards import render_calendar

GRAPHQL_URL = "https://api.github.com/graphql"
DESTINATION = Path(__file__).resolve().parents[1] / "assets" / "contributions.svg"
QUERY = """
query ProfileCalendar($login: String!) {
  user(login: $login) {
    login
    contributionsCollection {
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


class TemporaryError(CalendarError):
    """A network or service failure may succeed on retry."""


def checked_response(response):
    status = response.status_code
    if status in RETRY_HTTP or (status == 403 and (
        response.headers.get("X-RateLimit-Remaining") == "0" or "Retry-After" in response.headers
    )):
        raise TemporaryError(f"GitHub returned HTTP {status}")
    if status in (401, 403):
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


def parse_calendar(payload, owner):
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
    # This is GitHub's default year, including its calendar-boundary padding.
    if not 365 <= len(dates) <= 373 or any((b - a).days != 1 for a, b in zip(dates, dates[1:])):
        raise CalendarError("GitHub returned an incomplete, duplicate, or non-contiguous rolling calendar")
    if sum(day["count"] for day in days) != total:
        raise CalendarError("GitHub's returned calendar total disagrees with its daily counts")
    return total, days, restricted


def graphql_calendar(owner, token):
    def request():
        response = checked_response(requests.post(
            GRAPHQL_URL,
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
            json={"query": QUERY, "variables": {"login": owner}},
            timeout=(5, 20),
        ))
        try:
            payload = response.json()
        except ValueError as error:
            raise CalendarError("GitHub GraphQL did not return valid JSON") from error
        return parse_calendar(payload, owner)

    return retry(request)


def verify_public_calendar(owner, total, days, restricted):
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
        if (public_range.keys() != expected.keys() or sum(public_range.values()) != total
                or restricted and public_range != expected):
            raise TemporaryError("GraphQL counts could not be confirmed against the anonymous public calendar")
        return sum(public_range[date] != count for date, count in expected.items())

    try:
        differences = retry(request)
    except CalendarError as error:
        raise CalendarError(
            "Could not confirm that GraphQL counts match the anonymous public calendar. "
            "The last good graph was kept. Check calendar visibility and try again."
        ) from error
    print("The GraphQL and anonymous public calendars cover the same dates and have the same total.")
    if differences:
        print(f"{differences} daily counts differ between the two surfaces; the SVG uses GraphQL's daily values.")


def fetch_calendar(owner):
    builtin = os.environ.get("GITHUB_TOKEN")
    read_token = os.environ.get("CONTRIBUTIONS_READ_TOKEN")
    if builtin:
        try:
            calendar = graphql_calendar(owner, builtin)
            if calendar[2]:
                verify_public_calendar(owner, *calendar)
        except AccessDenied:
            print("The built-in GITHUB_TOKEN cannot read the contribution calendar.")
        else:
            print("GitHub GraphQL accepted the built-in GITHUB_TOKEN.")
            return calendar[:2]

    if not read_token:
        raise CalendarError("Set the repository Actions secret CONTRIBUTIONS_READ_TOKEN if the built-in token lacks access.")
    calendar = graphql_calendar(owner, read_token)
    verify_public_calendar(owner, *calendar)
    print("GitHub GraphQL accepted CONTRIBUTIONS_READ_TOKEN with public calendar parity.")
    return calendar[:2]


def render_data(total, days):
    monthly = defaultdict(int)
    longest = streak = 0
    for day in days:
        monthly[day["date"][:7]] += day["count"]
        streak = streak + 1 if day["count"] else 0
        longest = max(longest, streak)
    # Preserve yesterday's current streak while today has no activity yet.
    current = 0
    for day in reversed(days if days[-1]["count"] else days[:-1]):
        if not day["count"]:
            break
        current += 1
    return {
        "total_contributions": total,
        "days": days,
        "monthly": [{"month": month, "total": count} for month, count in sorted(monthly.items())],
        "current_streak": {"length": current},
        "longest_streak": {"length": longest},
        "best_day": max(days, key=lambda day: day["count"]),
    }


def generate(owner, destination):
    total, days = fetch_calendar(owner)
    svg = render_calendar(render_data(total, days)).encode("utf-8")
    ElementTree.fromstring(svg)
    print(f"{owner}: {total:,} contributions across {days[0]['date']} to {days[-1]['date']}.")
    for day in days[-3:]:
        print(f"{day['date']}: {day['count']:,}")
    if destination.is_file() and destination.read_bytes() == svg:
        print("Contribution SVG is unchanged.")
        return

    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(dir=destination.parent, delete=False) as output:
            temporary = Path(output.name)
            output.write(svg)
        os.replace(temporary, destination)
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)
    print(f"Wrote {destination}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", default=os.environ.get("GITHUB_REPOSITORY"))
    parser.add_argument("--output", type=Path, default=DESTINATION)
    args = parser.parse_args()
    repo = args.repository.split("/") if args.repository else []
    if (len(repo) != 2 or not re.fullmatch(r"[A-Za-z0-9-]+", repo[0])
            or repo[0].casefold() != repo[1].casefold()):
        parser.error("Pass the profile repository as --repository OWNER/OWNER (or set GITHUB_REPOSITORY).")
    try:
        generate(repo[0], args.output)
    except (CalendarError, requests.RequestException, ElementTree.ParseError, OSError) as error:
        print(f"Contribution refresh failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
