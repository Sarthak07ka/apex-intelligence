from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from research import derived_batch


class DerivedBatchTests(unittest.TestCase):
    def test_unchanged_fingerprints_skip_completed_studies(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = root / "data"
            store.mkdir()
            (store/"2023_1_analysis.sqlite").write_bytes(b"index")
            def publish(*args):
                (store/"2023_1_pace.json").write_text("{}")
            with patch.object(derived_batch,"ROOT",root), patch.object(
                    derived_batch.pace,"build",side_effect=publish) as build:
                result = derived_batch.run(root/"missing.sqlite")
                self.assertEqual(result["2023_1_pace"]["status"],"ready")
                derived_batch.run(root/"missing.sqlite")
                build.assert_called_once()
                (store/"2023_1_pace.json").unlink()
                derived_batch.run(root/"missing.sqlite")
                self.assertEqual(build.call_count,2)
