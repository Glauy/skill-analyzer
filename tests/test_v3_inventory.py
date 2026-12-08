import tempfile
import unittest
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from core import build_inventory

class TestInventory(unittest.TestCase):
    def test_reference_graph_and_broken_links(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "docs").mkdir()
            (root / "SKILL.md").write_text("[guide](docs/guide.md)\n[missing](docs/no.md)\n", encoding="utf-8")
            (root / "docs" / "guide.md").write_text("# Guide\n", encoding="utf-8")
            result = build_inventory(root)
            self.assertEqual(result["file_count"], 2)
            self.assertEqual(len(result["references"]), 2)
            self.assertEqual(len(result["broken_references"]), 1)
            self.assertEqual(result["broken_references"][0]["target"], "docs/no.md")

if __name__ == "__main__":
    unittest.main()
