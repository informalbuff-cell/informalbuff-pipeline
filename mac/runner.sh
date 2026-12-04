#!/bin/bash
# Website-only worker; GitHub Actions remains the sole social edition owner.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
PIPELINE="$ROOT/pipeline"
LOG="$PIPELINE/state/mac-runner.log"
LOCK="$PIPELINE/state/mac-runner.lock"
mkdir -p "$PIPELINE/state"
say() { printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" >> "$LOG"; }
# A stale lock deliberately blocks writes until an operator checks its owner.
if ! mkdir "$LOCK" 2>/dev/null; then say 'Worker already running or stale lock requires inspection'; exit 1; fi
printf '%s\n' "$$" > "$LOCK/pid"
TARGET=0
CONFIRMED=0
ATTEMPTS=0
SCANNED=0
MODEL_ATTEMPTS=0
OUTCOME='infrastructure-failure'
STARTED=$(date +%s)
# Keep a margin below 45 minutes. A full worker can need 45+45+640+30 seconds.
DEADLINE=$((STARTED + 2670))
WORKER_BUDGET=800
cleanup() {
  status=$?
  trap - EXIT
  python3 - "$PIPELINE/state/mac-batch-result.json" "$TARGET" "$CONFIRMED" "$ATTEMPTS" "$SCANNED" "$OUTCOME" "$status" "$MODEL_ATTEMPTS" "$STARTED" "$(date +%s)" >> "$LOG" <<'PYSUMMARY'
import json, pathlib, sys
path = pathlib.Path(sys.argv[1])
target, written, attempts, scanned, status = map(int, [*sys.argv[2:6], sys.argv[7]])
result = {'target': target, 'confirmedWritten': written, 'attempts': attempts, 'scanned': scanned, 'outcome': sys.argv[6], 'exitCode': status, 'targetMet': target > 0 and written >= target and status == 0, 'unconfirmedOutcome': sys.argv[6].startswith('uncertain')}
result.update(modelAttempts=int(sys.argv[8]), startedAtEpoch=int(sys.argv[9]), finishedAtEpoch=int(sys.argv[10]), elapsedSeconds=max(0, int(sys.argv[10])-int(sys.argv[9])))
# An attempt can include both writing and factual-audit requests; this is not token usage.
result['noModelAttempts'] = attempts > 0 and not result['unconfirmedOutcome'] and result['modelAttempts'] == 0
temporary = path.with_suffix('.tmp')
temporary.write_text(json.dumps(result, indent=2))
temporary.replace(path)
print(json.dumps(result))
PYSUMMARY
  if [ "$status" -ne 0 ]; then say "FAILED (exit $status)"; fi
  rm -f "$LOCK/pid" "$LOCK/sweep.json" "$LOCK/prepare.json" "$LOCK/attempt.json"
  rmdir "$LOCK"
  exit "$status"
}
trap cleanup EXIT
worker_pid=""
stop() {
  trap - INT TERM
  OUTCOME='interrupted-before-worker'
  if [ -n "$worker_pid" ]; then
    OUTCOME='uncertain-interrupted'
    say 'Run interrupted during a worker; stopping without publication replay'
    kill -TERM "$worker_pid" 2>/dev/null || true
    wait "$worker_pid" 2>/dev/null || true
  fi
  exit 143
}
trap stop INT TERM
case "${NEWS_BATCH_TARGET-drain}" in
  drain) TARGET=0 ;;
  1|2) TARGET="${NEWS_BATCH_TARGET-2}" ;;
  *) OUTCOME='invalid-target'; say 'Invalid NEWS_BATCH_TARGET; only drain, 1 or 2 is supported'; exit 1 ;;
esac
MAX_ATTEMPTS=$((TARGET * 3))
misses=0
label=${TARGET}
if [ "$TARGET" -eq 0 ]; then label="drain"; fi
say '=== Website run started ==='
INGEST_API_KEY=$(python3 - "$ROOT/news-portal/.env.ingest" <<'PY'
import pathlib, sys
key = next(line.split('=', 1)[1].strip().strip(chr(34) + chr(39)) for line in pathlib.Path(sys.argv[1]).read_text().splitlines() if line.startswith('INGEST_API_KEY='))
assert key, 'INGEST_API_KEY missing'
print(key)
PY
)
export INGEST_API_KEY
say 'Sweeping feeds...'
curl -fsS --max-time 90 -o "$LOCK/sweep.json" -H "x-ingest-key: $INGEST_API_KEY" 'https://informalbuff.vercel.app/api/cron/ingest'
python3 - "$LOCK/sweep.json" >> "$LOG" <<'PY'
import json, sys
result = json.load(open(sys.argv[1]))
assert result.get('ok') is True and not result.get('databaseFailures'), 'Feed sweep failed'
print(json.dumps({k: result.get(k) for k in ('ok', 'fetched', 'inserted', 'failures', 'databaseFailures')}))
PY
say 'Preparing bounded source/media queue (no model calls)...'
if ! curl -fsS --max-time 150 -o "$LOCK/prepare.json" -H "x-ingest-key: $INGEST_API_KEY" 'https://informalbuff.vercel.app/api/cron/prepare'; then
  say 'Preparation HTTP request failed; writer not started'
  exit 1
fi
if ! python3 - "$LOCK/prepare.json" >> "$LOG" 2>&1 <<'PYVALIDATE'
import json, sys
result = json.load(open(sys.argv[1]))
assert result.get('ok') is True, 'Preparation failed'
assert type(result.get('modelCalls')) is int and result['modelCalls'] == 0, 'Preparation unexpectedly invoked a model'
assert type(result.get('published')) is int and result['published'] == 0, 'Preparation unexpectedly published an article'
assert type(result.get('scanned')) is int and 0 <= result['scanned'] <= 3, 'Preparation scan bound invalid'
assert type(result.get('ready')) is int and 0 <= result['ready'] <= result['scanned'], 'Preparation ready count invalid'
assert isinstance(result.get('results'), list) and len(result['results']) == result['scanned'], 'Preparation result count invalid'
print(json.dumps({k: result[k] for k in ('ok', 'scanned', 'ready', 'modelCalls', 'published')}))
PYVALIDATE
then
  say 'Preparation receipt invalid; writer not started'
  exit 1
fi
say 'Preparation complete; READY count is not a publication or throughput receipt'
# A gate rejection is not an infrastructure failure: try another candidate,
# bounded distinct attempts, accumulating only confirmed publication receipts.
offset=$(( $(date -u +%H | sed 's/^0//') % 13 ))
excluded=""
for ((attempt=1; TARGET==0 || attempt<=MAX_ATTEMPTS; attempt++)); do
  remaining=$((DEADLINE - $(date +%s)))
  if [ "$TARGET" -gt 0 ] && [ "$remaining" -lt "$WORKER_BUDGET" ]; then
    OUTCOME='deadline-zero'
    if [ "$CONFIRMED" -gt 0 ]; then OUTCOME='deadline-partial'; fi
    say "Insufficient run budget for another full worker; confirmed $CONFIRMED/$TARGET, no new generation started"
    exit 2
  fi
  desk_offset=$(( (offset + attempt - 1) % 13 ))
  ATTEMPTS=$attempt
  say "Writing with local Gemma (attempt $attempt, target $label, desk offset $desk_offset)..."
  python3 "$PIPELINE/mac/local-write.py" "$desk_offset" "$excluded" "$LOCK/attempt.json" >> "$LOG" 2>&1 &
  worker_pid=$!
  while kill -0 "$worker_pid" 2>/dev/null; do
    if [ "$TARGET" -gt 0 ] && [ "$(date +%s)" -ge "$((DEADLINE - 35))" ]; then
      OUTCOME='uncertain-deadline'
      say 'Run deadline reached; terminating own worker, publication outcome uncertain: no replay'
      kill -TERM "$worker_pid" 2>/dev/null || true
      for ((grace=0; grace<30; grace++)); do
        kill -0 "$worker_pid" 2>/dev/null || break
        sleep 1
      done
      if kill -0 "$worker_pid" 2>/dev/null; then
        say 'Worker cleanup grace expired; owned services may require reconciliation after force-stop'
        kill -KILL "$worker_pid" 2>/dev/null || true
      fi
      wait "$worker_pid" 2>/dev/null || true
      worker_pid=""
      exit 1
    fi
    sleep 1
  done
  status=0
  wait "$worker_pid" || status=$?
  worker_pid=""
  # Startup, HTTP and uncertain infrastructure errors must not be replayed.
  if [ "$status" -ne 0 ] && [ "$status" -ne 2 ]; then
    OUTCOME='uncertain-worker-failure'
    say 'Worker infrastructure/publication outcome is uncertain; stopping without replay'
    exit "$status"
  fi
  OUTCOME='uncertain-receipt'
  receipt=$(python3 - "$LOCK/attempt.json" "$excluded" "$status" "$TARGET" <<'PY'
import json, sys
result = json.load(open(sys.argv[1]))
assert result.get('ok') is True, 'Invalid write receipt'
written = result.get('written')
assert type(written) is int and 0 <= written <= 1, 'One-story worker publication count invalid'
assert (written > 0) == (sys.argv[3] == '0'), 'Worker status/receipt mismatch'
model_attempts = result.get('modelAttempts')
items = result.get('results')
assert isinstance(items, list), 'Missing candidate receipts'
assert type(model_attempts) is int and 0 <= model_attempts <= len(items), 'Invalid model-attempt receipt'
assert sum(item.get('status') == 'published' for item in items) == written, 'Publication receipt count mismatch'
ids = [x for x in sys.argv[2].split(',') if x]
for item in items:
    candidate = str(item['id'])
    assert candidate.isdecimal() and int(candidate) > 0, 'Invalid candidate receipt'
    assert candidate not in ids, 'Worker reselected an attempted candidate'
    ids.append(candidate)
# The write route accepts at most 54 exclusions; published IDs are also retired by the database.
if sys.argv[4] != '0': assert len(ids) <= 54, 'Candidate exclusion bound exceeded'
print(','.join(ids[-54:]), written, len(items), model_attempts, sep='|')
PY
)
  IFS='|' read -r excluded delta scanned_delta model_delta <<< "$receipt"
  OUTCOME='running'
  CONFIRMED=$((CONFIRMED + delta))
  SCANNED=$((SCANNED + scanned_delta))
  MODEL_ATTEMPTS=$((MODEL_ATTEMPTS + model_delta))
  if [ "$TARGET" -eq 0 ]; then
    if [ "$delta" -gt 0 ]; then misses=0; else misses=$((misses + 1)); fi
    # One full desk rotation without a publication is enough; don't spin on rejects.
    if [ "$misses" -ge 13 ]; then
      OUTCOME='no-progress'
      if [ "$CONFIRMED" -gt 0 ]; then
        say "Queue run finished: $CONFIRMED confirmed; no publication across the last 13 desk turns"
        exit 0
      fi
      exit 2
    fi
  elif [ "$CONFIRMED" -ge "$TARGET" ]; then
    OUTCOME='target-met'
    say "=== Website run completed: confirmed $CONFIRMED/$TARGET (attempt $attempt/$MAX_ATTEMPTS) ==="
    exit 0
  fi
  say "Attempt $attempt finished; confirmed $CONFIRMED (mode $label), editorial/photo gates retained"
done
OUTCOME='zero-write'
if [ "$CONFIRMED" -gt 0 ]; then OUTCOME='partial'; fi
say "Batch target not met: confirmed $CONFIRMED/$TARGET after $ATTEMPTS distinct sequential attempts"
exit 2
