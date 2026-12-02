"""Gate optional scheduled ingestion without exposing secret values."""
import os
from pathlib import Path


def main():
    ready = bool(os.environ.get('EIA_API_KEY', '').strip())
    event = os.environ.get('GITHUB_EVENT_NAME', 'workflow_dispatch')
    if os.environ.get('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'], 'a') as output:
            output.write(f"ready={'true' if ready else 'false'}\n")
    message = ('EIA ingestion is configured. Database storage is optional; snapshots are uploaded as artifacts.'
               if ready else 'Ingestion not configured: add repository secret EIA_API_KEY under Settings → Secrets and variables → Actions. The saved public evaluation is unaffected. No ingestion was attempted.')
    print(message)
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as summary:
            summary.write(f"## Scheduled ingestion configuration\n\n{message}\n")
    if not ready and event != 'schedule':
        raise SystemExit('Manual ingestion requires the EIA_API_KEY repository secret.')


if __name__ == '__main__':
    main()
