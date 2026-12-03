#!/usr/bin/env python3
"""Read existing receipts; never start models, change schedules or publish."""
import datetime
import json
import pathlib
import sys


def report(text, limit=12):
    runs = []
    current = None
    last_timestamp = None
    for line in text.splitlines():
        if len(line) >= 19 and line[4:5] == '-' and line[10:11] == ' ':
            last_timestamp = line[:19]
        if ' === Website run started ===' in line:
            current = {'startedAt': line[:19], 'modelAttempts': 0, 'scanned': 0}
            continue
        if current is None:
            continue
        try:
            data = json.loads(line)
        except (ValueError, TypeError):
            continue
        if not isinstance(data, dict):
            continue
        if isinstance(data.get('modelAttempts'), int):
            current['modelAttempts'] += data['modelAttempts']
        if isinstance(data.get('scanned'), int) and 'target' not in data:
            current['scanned'] += data['scanned']
        if {'target', 'confirmedWritten', 'exitCode', 'outcome'} <= data.keys():
            current.update(data)
            # Cleanup follows a timestamped completion/failure marker. Locate it
            # independently so a startup-only failure still has a measured end.
            current['endedAt'] = last_timestamp
            runs.append(current)
            current = None
    selected = runs[-limit:]
    elapsed = 0
    written = 0
    for run in selected:
        duration = (datetime.datetime.fromisoformat(run['endedAt']) - datetime.datetime.fromisoformat(run['startedAt'])).total_seconds()
        run['elapsedSeconds'] = max(0, duration)
        elapsed += run['elapsedSeconds']
        written += run['confirmedWritten']
    return {
        'completedRuns': len(selected),
        'confirmedWritten': written,
        'activeSeconds': elapsed,
        'observedSecondsPerConfirmedArticle': round(elapsed / written, 1) if written else None,
        'hypotheticalContinuousSerialArticlesPerDay': int(86400 * written / elapsed) if elapsed and written else None,
        'requiredSecondsPerArticleFor1000PerDay': 86.4,
        'caveat': 'Observed receipts only; continuous serial estimate excludes idle scheduling and is not a capacity guarantee. No editorial or image-rights audit is implied.',
        'runs': selected,
    }


if __name__ == '__main__':
    path = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else pathlib.Path(__file__).resolve().parents[1] / 'state/mac-runner.log'
    print(json.dumps(report(path.read_text()), indent=2))
