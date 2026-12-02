import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import pandas as pd

spec = importlib.util.spec_from_file_location('ingest_eia', Path(__file__).resolve().parents[1] / 'scripts/ingest_eia.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

class UtcIngestionTest(unittest.TestCase):
    def test_dst_transitions_keep_all_utc_hours(self):
        for start in ['2025-03-09T00:00Z', '2026-11-01T00:00Z']:
            times = pd.date_range(start, periods=24, freq='h')
            response = {'response': {'data': [{'period': t.strftime('%Y-%m-%dT%H'), 'value': '20000'} for t in times]}}
            with tempfile.TemporaryDirectory() as d, patch.object(module, 'OUT', Path(d)), patch.object(module, 'fetch_page', return_value=response), patch.dict(module.os.environ, {'DATABASE_URL': ''}):
                path = module.ingest('CISO', 'start', 'end', 'test-key')
                frame = pd.read_parquet(path)
                self.assertEqual(list(frame.timestamp), list(times))
                self.assertEqual(len(frame), 24)
                self.assertTrue((frame.timestamp.diff().dropna() == pd.Timedelta(hours=1)).all())
