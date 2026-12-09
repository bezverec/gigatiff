import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location("quality", Path(__file__).resolve().parents[1]
                                            / "assess-jp2-release-quality.py")
quality = importlib.util.module_from_spec(spec)
spec.loader.exec_module(quality)


class ReleasePolicyTests(unittest.TestCase):
    def row(self, **overrides):
        return {"Pixels": 100, "MaxRgb": 0, "MaxAlpha": 0, "NonOpaque": 0, **overrides}

    def test_irreversible_allows_one_not_two(self):
        p = {"format": "jp2", "qmfbid": [0, 0, 0], "qntsty": [2, 2, 2]}
        self.assertEqual(quality.tolerance(p), 1)
        self.assertTrue(quality.pixel_passes(self.row(MaxRgb=1), quality.tolerance(p)))
        self.assertFalse(quality.pixel_passes(self.row(MaxRgb=2), quality.tolerance(p)))

    def test_reversible_requires_exact(self):
        p = {"format": "jp2", "qmfbid": [1, 1, 1], "qntsty": [0, 0, 0]}
        self.assertEqual(quality.tolerance(p), 0)
        self.assertFalse(quality.pixel_passes(self.row(MaxRgb=1), quality.tolerance(p)))

    def test_tiff_requires_exact(self):
        self.assertEqual(quality.tolerance({"format": "tiff"}), 0)

    def test_mixed_or_unknown_profiles_fail_closed(self):
        for wavelet, quantization in [([], []), ([0, 1], [2, 0]), ([4], [2]), ([0], [])]:
            with self.assertRaises(ValueError):
                quality.tolerance({"format": "jp2", "qmfbid": wavelet, "qntsty": quantization})

    def test_alpha_is_never_tolerated(self):
        self.assertFalse(quality.pixel_passes(self.row(MaxAlpha=1), 1))
        self.assertFalse(quality.pixel_passes(self.row(NonOpaque=1), 1))

    def test_concurrent_output_requires_exact(self):
        self.assertFalse(quality.pixel_passes(self.row(MaxRgb=1), 0))

    def test_invalid_pixel_statistics_fail(self):
        for overrides in ({"MaxRgb": float("nan")}, {"MaxRgb": -1},
                          {"Pixels": 0}, {"MaxAlpha": float("inf")}, {"MaxRgb": True}):
            self.assertFalse(quality.pixel_passes(self.row(**overrides), 1))

    def test_matrix_missing_and_duplicate_entries_fail(self):
        for rows in ([], [{"id": 1}, {"id": 1}]):
            with self.assertRaises(ValueError):
                quality.check_keys(rows, ("id",), {(1,)})

    def test_fixture_hash_mismatch_fails(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "example.jp2").write_bytes(b"not the reviewed source")
            with self.assertRaises(ValueError):
                quality.load_profiles({"fixtures": [{"id": "example.jp2", "sha256": "0" * 64}]}, root)


if __name__ == "__main__":
    unittest.main()
