# Contribution graph refresh

**Update contribution graph** queries exactly 365 UTC calendar dates, from midnight 364 days ago through the current instant, including today's contributions. The GitHub GraphQL `totalContributions` value is the total shown. The latest UTC date appears in the chart. All cards use the same fresh aggregate snapshot.

The workflow stages `assets/contributions.svg`, `contrib-heatmap.svg`, `stats.svg`, `data/contributions.json`, and the four standalone contribution SVGs in `cards/`. The README uses the combined SVG. Older versioned card files are historical snapshots. A fetch or render failure leaves the published files intact. Unchanged artifacts produce no commit.

## Private contribution counts

1. On your GitHub profile, open **Contribution settings → Private contributions** to show anonymized private contribution counts.
2. In **GitHub Settings → Developer settings → Personal access tokens → Tokens (classic)**, create a token with `read:user`. Start with that scope only. GitHub documents it for private and internal contribution counts. No repository write scope is needed for this read step.
3. In this repository, open **Settings → Secrets and variables → Actions → New repository secret**. Save the token as `CONTRIBUTIONS_READ_TOKEN`.
4. Go to **Actions → Update contribution graph → Run workflow** on `main`. In the logs, confirm that the fetch step selected `CONTRIBUTIONS_READ_TOKEN`. Compare the logged total and date range with GitHub's public contribution calendar. Its default view can include extra calendar-boundary dates. To compare precisely, use only the dates in the logged UTC range.

The fetch step in `.github/workflows/update-contributions.yml` passes the secret as the environment variable of the same name. When set, the script uses it in preference to the built-in token. The script requires every PAT-returned count to match the anonymous public calendar in the same UTC window before publishing. If access is denied or counts differ, the run fails and preserves the last good artifacts. A rejected PAT never falls back to the built-in token. For an invalid or expired PAT, regenerate it and update the repository secret. For an SSO denial, open the token's **Configure SSO** menu and authorize the relevant organization. When the secret is unset, the workflow emits a warning and uses the built-in `GITHUB_TOKEN` for public-profile counts. Git pushes always use the built-in token with `contents: write`.

## Schedule and recovery

The cron is `17 */3 * * *` UTC. The workflow also runs on relevant pushes to `main` and on manual dispatch. It avoids the start of the hour, when GitHub Actions is busiest. GitHub can still delay or drop scheduled runs. The workflow shares a concurrency group with the profile artwork jobs. It retries a rejected non-fast-forward push only if the intervening commits left the contribution inputs and outputs untouched. Branch protections stay in place.

GitHub may disable scheduled workflows after 60 days of inactivity in a public repository. An independent scheduler can call `POST /repos/OWNER/OWNER/actions/workflows/update-contributions.yml/dispatches` with `{"ref":"main"}`. Give that scheduler a **separate** fine-grained PAT or GitHub App credential with **Actions: write** for this repository only. If GitHub disables the workflow, re-enable it in Actions or use the enable endpoint before dispatching.

[GitHub calendar fields](https://docs.github.com/en/graphql/reference/users) · [Private contribution visibility](https://docs.github.com/en/account-and-profile/how-tos/contribution-settings/manage-visibility-settings-for-private-contributions-and-achievements) · [Workflow dispatch API](https://docs.github.com/en/rest/actions/workflows) · [Schedule limits](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/disable-and-enable-workflows)
