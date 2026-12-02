import importlib.util
from pathlib import Path
import unittest
import pandas as pd

spec = importlib.util.spec_from_file_location('snapshot_quality', Path(__file__).resolve().parents[1] / 'scripts/evaluate_snapshot.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

class SnapshotQualityTest(unittest.TestCase):
    def test_complete(self):
        result = module.assess(pd.DataFrame({'timestamp': pd.date_range('2025-01-01', periods=2160, freq='h', tz='UTC')}))
        self.assertTrue(result['evaluation_ready'])

    def test_gap(self):
        frame = pd.DataFrame({'timestamp': pd.date_range('2025-01-01', periods=2160, freq='h', tz='UTC')}).drop(100)
        result = module.assess(frame)
        self.assertEqual(result['missing_hours'], 1)
        self.assertFalse(result['evaluation_ready'])

    def test_short(self):
        self.assertFalse(module.assess(pd.DataFrame({'timestamp': pd.date_range('2025-01-01', periods=48, freq='h', tz='UTC')}))['evaluation_ready'])
