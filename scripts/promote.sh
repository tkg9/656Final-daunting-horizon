#!/usr/bin/env bash
# Promote one commit from main to the production service on Render.
#
# Purpose: production is updated on purpose, after staging has served the same
#          commit and passed the smoke check. Merging to main deploys staging only.
# Inputs:  scripts/promote.sh [--dry-run] [--rollback] <commit>
#          RENDER_API_KEY                 Render API key (never printed or written)
#          RENDER_PRODUCTION_SERVICE_ID   the production service, srv-...
#          RENDER_STAGING_SERVICE_ID      the staging service, srv-... (not needed with --rollback)
#          STAGING_URL, PRODUCTION_URL    optional overrides of the two origins
#          WAIT_SECONDS, POLL_SECONDS     optional: how long to wait for the deploy, and how often to ask
# Effects: prints the commit production is on, starts a deploy of <commit> on production,
#          waits until it is live or has failed, then runs scripts/site_smoke.py against production.
#          --dry-run does every check and stops before the deploy.
#          --rollback skips the staging checks, to put an earlier commit back.
# Example: scripts/promote.sh 92d750f
set -euo pipefail

STAGING_URL="${STAGING_URL:-https://daunting-horizon-staging.onrender.com}"
PRODUCTION_URL="${PRODUCTION_URL:-https://stagecraft.stream}"
WAIT_SECONDS="${WAIT_SECONDS:-900}"
POLL_SECONDS="${POLL_SECONDS:-15}"
API="https://api.render.com/v1"

die() { echo "promote: $*" >&2; exit 1; }

case "$-" in *x*) die "run without tracing (bash -x): it would print the API key" ;; esac

dry_run=0
rollback=0
commit=""
for arg in "$@"; do
    case "$arg" in
        --dry-run) dry_run=1 ;;
        --rollback) rollback=1 ;;
        -*) die "unknown option $arg" ;;
        *) [ -z "$commit" ] || die "give one commit"; commit="$arg" ;;
    esac
done
[ -n "$commit" ] || die "usage: scripts/promote.sh [--dry-run] [--rollback] <commit>"
[ -n "${RENDER_API_KEY:-}" ] || die "RENDER_API_KEY is not set"
[ -n "${RENDER_PRODUCTION_SERVICE_ID:-}" ] || die "RENDER_PRODUCTION_SERVICE_ID is not set"
[ "$rollback" = 1 ] || [ -n "${RENDER_STAGING_SERVICE_ID:-}" ] || die "RENDER_STAGING_SERVICE_ID is not set"

cd "$(dirname "$0")/.."

# The key goes to curl on stdin so it never appears in the process list.
api() {
    local method="$1" path="$2" body="${3:-}"
    printf 'Authorization: Bearer %s\n' "$RENDER_API_KEY" |
        curl --fail --silent --show-error --max-time 30 -X "$method" "$API$path" \
            -H @- -H "Accept: application/json" -H "Content-Type: application/json" ${body:+--data "$body"}
}

# Prints one field of the JSON object on stdin; fails without output on anything else.
field() {
    python3 -c '
import json, sys
try:
    print(json.load(sys.stdin)[sys.argv[1]])
except (ValueError, KeyError, TypeError):
    sys.exit(1)' "$1"
}

# Prints the commit a service is serving: the newest deploy whose status is live.
serving() {
    api GET "/services/$1/deploys?limit=20" | python3 -c '
import json, sys
try:
    live = [d["deploy"]["commit"]["id"] for d in json.load(sys.stdin) if d["deploy"]["status"] == "live"]
except (ValueError, KeyError, TypeError):
    sys.exit(1)
print(live[0] if live else "")'
}

git fetch --quiet origin main
sha="$(git rev-parse --verify --quiet "$commit^{commit}")" || die "$commit is not a commit in this repository"
git merge-base --is-ancestor "$sha" origin/main || die "$sha is not on main"
echo "Commit $sha: $(git log -1 --format=%s "$sha")"

if [ "$rollback" = 0 ]; then
    staged="$(serving "$RENDER_STAGING_SERVICE_ID")" || die "could not read staging's deploys from Render; production was not touched"
    [ "$staged" = "$sha" ] || die "staging is serving ${staged:-nothing}, not $sha. Wait for staging to deploy it, or use --rollback for an earlier commit."
    echo "Staging is serving this commit. Checking staging."
    python3 scripts/site_smoke.py "$STAGING_URL" || die "the staging smoke check failed; production was not touched"
fi

previous="$(serving "$RENDER_PRODUCTION_SERVICE_ID")" || die "could not read production's deploys from Render; production was not touched"
echo "Production is on ${previous:-no live deploy}."

if [ "$dry_run" = 1 ]; then
    echo "Dry run: every check passed. Production was not touched."
    exit 0
fi

deploy="$(api POST "/services/$RENDER_PRODUCTION_SERVICE_ID/deploys" "{\"commitId\": \"$sha\"}" | field id)" ||
    die "Render did not confirm the deploy. It may have started: look at the dashboard before running this again."
echo "Deploy $deploy started on production."

waited=0
while :; do
    status="$(api GET "/services/$RENDER_PRODUCTION_SERVICE_ID/deploys/$deploy" | field status)" || status="unknown"
    case "$status" in
        live) break ;;
        build_failed | update_failed | pre_deploy_failed | canceled | deactivated)
            die "deploy $deploy ended as $status; production is still on ${previous:-its previous build}" ;;
    esac
    [ "$waited" -lt "$WAIT_SECONDS" ] || die "deploy $deploy is still $status after $WAIT_SECONDS seconds; look at the dashboard"
    sleep "$POLL_SECONDS"
    waited=$((waited + POLL_SECONDS))
done
echo "Deploy $deploy is live. Checking production."

python3 scripts/site_smoke.py "$PRODUCTION_URL" ||
    die "production is on $sha but its smoke check failed. To go back: scripts/promote.sh --rollback ${previous:-<previous commit>}"
echo "Production is live on $sha and passed the smoke check."
