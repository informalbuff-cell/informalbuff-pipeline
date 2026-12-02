#!/bin/bash
# Slot guard: if the edition that should have posted in the last 45 minutes
# didn't actually appear on Instagram, dispatch the pipeline by hand.
#
# GitHub drops scheduled runs often enough that this is the difference between
# a late edition and a missing one. Runs four times a day from OpenClaw.
set -u

ROOT="/Users/madhavavarma/.openclaw/workspace"
LOG="$ROOT/pipeline/state/slot-guard.log"
mkdir -p "$(dirname "$LOG")"

say() { printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" >> "$LOG"; }

# Credentials
set -a
. "$ROOT/.secrets/meta.env"
set +a
GH_TOKEN=$(printf "protocol=https\nhost=github.com\n\n" | git credential fill 2>/dev/null | grep '^password=' | cut -d= -f2-)
[ -z "${GH_TOKEN:-}" ] && { say "no github token"; exit 0; }

# Which slot are we responsible for? Any slot that finished 51-200 minutes
# ago: GitHub delays runs by up to 50 minutes, so acting earlier than that
# would race the scheduler instead of covering for it.
SLOT=""
SLOT_AGE=0
NOW_EPOCH=$(date +%s)
for spec in "05:30 morning" "12:30 afternoon" "17:30 evening" "20:30 night"; do
  set -- $spec
  HHMM="$1"; NAME="$2"
  SLOT_EPOCH=$(TZ=Asia/Kolkata date -j -f "%Y-%m-%d %H:%M" "$(TZ=Asia/Kolkata date +%Y-%m-%d) $HHMM" +%s 2>/dev/null)
  [ -z "$SLOT_EPOCH" ] && continue
  AGE=$(( (NOW_EPOCH - SLOT_EPOCH) / 60 ))
  if [ "$AGE" -gt 50 ] && [ "$AGE" -le 200 ]; then SLOT="$NAME"; SLOT_AGE=$AGE; fi
done
[ -z "$SLOT" ] && exit 0

# Latest Instagram post. An API failure is not evidence of a missed slot.
set -o pipefail
if ! LAST=$(curl -fsS -m 25 \
  "https://graph.facebook.com/v21.0/${IG_USER_ID}/media?fields=timestamp&limit=1&access_token=${META_PAGE_TOKEN}" \
  2>/dev/null | python3 -c 'import sys,json;d=json.load(sys.stdin)["data"];assert isinstance(d,list);print(d[0]["timestamp"] if d else "")' 2>/dev/null); then
  say "$SLOT Instagram status unavailable — not dispatching"
  exit 1
fi

AGE_MIN=999
if [ -n "$LAST" ]; then
  if ! AGE_MIN=$(python3 - "$LAST" <<'PY'
import sys, datetime
ts = sys.argv[1].replace('+0000','+00:00')
then = datetime.datetime.fromisoformat(ts)
now = datetime.datetime.now(datetime.timezone.utc)
print(int((now - then).total_seconds() // 60))
PY
); then
    say "$SLOT Instagram timestamp invalid — not dispatching"
    exit 1
  fi
fi

if [ "$AGE_MIN" -le "$SLOT_AGE" ]; then
  say "$SLOT ok — posted ${AGE_MIN}m ago, slot is ${SLOT_AGE}m old"
  exit 0
fi

# A run may already be queued or working — dispatching again posts twice.
if ! RECENT=$(curl -fsS -m 20 \
  -H "Authorization: Bearer $GH_TOKEN" \
  "https://api.github.com/repos/informalbuff-cell/informalbuff-pipeline/actions/runs?per_page=5" \
  | python3 -c '
import sys, json, datetime
d = json.load(sys.stdin)["workflow_runs"]
assert isinstance(d, list)
now = datetime.datetime.now(datetime.timezone.utc)
for r in d:
    is_recovery = r.get("event") == "workflow_dispatch" and str(r.get("display_title", "")).startswith("slot-recovery-")
    if r.get("status") in ("queued", "in_progress", "pending") and (r.get("event") == "schedule" or is_recovery):
        print("busy"); break
    if r.get("conclusion") == "success" and (r.get("event") == "schedule" or is_recovery):
        t = datetime.datetime.fromisoformat(r["created_at"].replace("Z", "+00:00"))
        if (now - t).total_seconds() < 1800:
            print("justran")
        break
' 2>/dev/null); then
  say "$SLOT GitHub run status unavailable — not dispatching"
  exit 1
fi

if [ -n "$RECENT" ]; then
  say "$SLOT still missing, but a run is $RECENT — not dispatching again"
  exit 0
fi

say "$SLOT MISSING — last post ${AGE_MIN}m ago, dispatching"
if ! CODE=$(curl -fsS -m 30 -X POST \
  -H "Authorization: Bearer $GH_TOKEN" \
  -H "Accept: application/vnd.github+json" \
  "https://api.github.com/repos/informalbuff-cell/informalbuff-pipeline/actions/workflows/ingest.yml/dispatches" \
  -d "{\"ref\":\"main\",\"inputs\":{\"slot_recovery\":\"true\",\"edition\":\"$SLOT\"}}" -o /dev/null -w '%{http_code}'); then
  say "$SLOT dispatch failed — verify GitHub before retry"
  exit 1
fi
[ "$CODE" = "204" ] || { say "$SLOT dispatch not accepted: HTTP $CODE"; exit 1; }
say "$SLOT dispatch accepted (delivery not yet confirmed)"
