# Contribution graph refresh

`Update contribution graph` reads the default rolling calendar from GitHub GraphQL. It takes the username from the profile repository owner and writes only `assets/contributions.svg`. The SVG keeps the red calendar, monthly chart, and streaks in one image. Its date label is the last day in the returned calendar. It omits the run time so identical calendar data produces identical bytes.

## Credentials and visibility

- The generation job tries GitHub's built-in `GITHUB_TOKEN` with `contents: read` first. The publishing job uses its own built-in token with `contents: write`.
- If GitHub denies the built-in token access to the calendar, add a repository Actions secret named `CONTRIBUTIONS_READ_TOKEN` in **Settings → Secrets and variables → Actions**. Use a dedicated GitHub credential with the least read access that passes the query. No write permission is required. The query has been verified with the local GitHub OAuth credential, which lacked `read:user` but had broader scopes than this workflow needs. Those broader scopes are unnecessary for publishing and should never be copied into the read secret. The minimum permissions for a separate token have not been independently verified.
- The SVG contains aggregate dates and counts only. A separate credential's result must match the anonymous public calendar's dates and total. If GitHub reports restricted contributions, every day must also match the public calendar. This protects private counts. Leave contribution visibility configured on GitHub.

You can also run the generator locally with `python scripts/fetch_contributions.py --repository OWNER/OWNER` after installing `scripts/requirements.txt`. Supply the read token through your local secret manager as `CONTRIBUTIONS_READ_TOKEN`.

## Schedule and recovery

The workflow is scheduled at 00:17, 06:17, 12:17, and 18:17 UTC. **Actions → Update contribution graph → Run workflow** requests an immediate refresh on the default branch. GitHub can delay scheduled jobs. Failed fetches keep the last good image. If publishing fails due to a concurrent update, rerun to fetch a fresh calendar. If a branch rule rejects the push, keep the rule and run a refresh through a PR that meets its requirements.

GitHub may disable a public repository's scheduled workflows after 60 days of inactivity. If the repo regularly goes idle, an independent scheduler can call `POST /repos/OWNER/OWNER/actions/workflows/update-contributions.yml/dispatches` with `{"ref":"main"}`, or the current default branch if it changes. Give a separate fine-grained PAT or GitHub App token **Actions: write** on this repository only and keep it in that scheduler's secret store. The scheduler must run independently of this repo's schedule. If GitHub has disabled the workflow, re-enable it in Actions or call the workflow enable endpoint before dispatching. Unchanged graphs produce no commit.

[GitHub calendar fields](https://docs.github.com/en/graphql/reference/users) · [Workflow dispatch and enable API](https://docs.github.com/en/rest/actions/workflows) · [Schedule limits](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/disable-and-enable-workflows)
