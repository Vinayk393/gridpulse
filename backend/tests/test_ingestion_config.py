import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/check_ingestion_config.py'

class ConfigurationTest(unittest.TestCase):
    def run_config(self, event, key):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'output'
            summary = Path(directory) / 'summary'
            env = {**os.environ, 'GITHUB_EVENT_NAME': event, 'EIA_API_KEY': key,
                   'GITHUB_OUTPUT': str(output), 'GITHUB_STEP_SUMMARY': str(summary)}
            result = subprocess.run([sys.executable, str(SCRIPT)], env=env, capture_output=True, text=True)
            return result, output.read_text(), summary.read_text()

    def test_schedule_missing_key_skips(self):
        result, output, summary = self.run_config('schedule', '')
        self.assertEqual(result.returncode, 0)
        self.assertIn('ready=false', output)
        self.assertIn('No ingestion was attempted', summary)

    def test_manual_missing_key_fails(self):
        result, output, _ = self.run_config('workflow_dispatch', '')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('ready=false', output)

    def test_configured_key_never_printed(self):
        key = 'test-only-secret-sentinel'
        result, output, summary = self.run_config('schedule', key)
        self.assertEqual(result.returncode, 0)
        self.assertIn('ready=true', output)
        self.assertNotIn(key, result.stdout + result.stderr + output + summary)

if __name__ == '__main__':
    unittest.main()
