"""Evaluate scheduled snapshots only when hourly coverage supports row lags."""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

import pandas as pd


def assess(frame):
    times = pd.to_datetime(frame.timestamp, utc=True).sort_values()
    expected = pd.date_range(times.iloc[0], times.iloc[-1], freq='h')
    missing = expected.difference(times)
    return {'rows': len(frame), 'start_utc': times.iloc[0].isoformat(),
            'end_utc': times.iloc[-1].isoformat(), 'missing_hours': len(missing),
            'duplicate_hours': int(times.duplicated().sum()),
            'evaluation_ready': len(frame) >= 60 * 24 + 336 + 24 and len(missing) == 0 and not times.duplicated().any()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, required=True)
    args = parser.parse_args()
    report = assess(pd.read_parquet(args.input))
    report['evaluation_status'] = 'running' if report['evaluation_ready'] else 'skipped: incomplete hourly coverage or insufficient history; no metrics generated'
    text = json.dumps(report, indent=2)
    print(text)
    output = args.input.parent.parent / 'processed/snapshot-quality.json'
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(text + '\n')
    if os.getenv('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as summary:
            summary.write('## Imported snapshot quality\n\n```json\n' + text + '\n```\n')
    if report['evaluation_ready']:
        subprocess.run([sys.executable, '-m', 'app.evaluate', '--input', str(args.input), '--min-train-days', '60'], check=True)


if __name__ == '__main__':
    main()
