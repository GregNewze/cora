import os
import unittest

import numpy as np

from cora.data import (AAMI, CLASSES, DS1, DS2, PRE, WIN, bandpass, load_record,
                       rr_features, segment)
from cora.metrics import report


class TestSplits(unittest.TestCase):
    def test_inter_patient_no_overlap(self):
        self.assertFalse(set(DS1) & set(DS2))
        self.assertEqual(len(DS1), 22)
        self.assertEqual(len(DS2), 22)
        for paced in (102, 104, 107, 217):
            self.assertNotIn(paced, DS1 + DS2)

    def test_aami_map(self):
        self.assertEqual(AAMI["L"], "N")
        self.assertEqual(AAMI["A"], "S")
        self.assertEqual(AAMI["E"], "V")
        self.assertNotIn("/", AAMI)   # marca-passo fica fora
        self.assertNotIn("Q", AAMI)


class TestRR(unittest.TestCase):
    def test_regular_rhythm_ratio_is_one(self):
        r = np.arange(0, 360 * 20, 360)          # 1 batimento por segundo
        f = rr_features(r)
        self.assertTrue(np.isnan(f[0]).any())
        self.assertTrue(np.isnan(f[-1]).any())
        np.testing.assert_allclose(f[5], [1, 1, 1, 1])

    def test_premature_beat_has_short_pre_long_post(self):
        r = list(range(0, 360 * 12, 360))
        r[8] -= 120                               # batimento adiantado
        f = rr_features(np.array(r))
        self.assertLess(f[8, 0], 0.8)
        self.assertGreater(f[8, 1], 1.2)


class TestSegment(unittest.TestCase):
    def test_shapes_labels_and_edges(self):
        sig = np.random.default_rng(0).normal(size=360 * 30)
        r = np.arange(50, 360 * 30, 360)          # o primeiro fica perto demais da borda
        sym = ["N"] * len(r)
        sym[5], sym[7], sym[9] = "V", "A", "+"     # '+' não é batimento: ignorado
        b = segment(sig, r, sym)
        self.assertEqual(b.x.shape[1], WIN)
        self.assertNotIn(50, b.pos)
        self.assertIn(CLASSES.index("V"), b.y)
        self.assertIn(CLASSES.index("S"), b.y)
        np.testing.assert_allclose(b.x.mean(1), 0, atol=1e-4)
        i = list(b.pos).index(r[5])
        np.testing.assert_allclose(b.x[i], (sig[r[5] - PRE:r[5] - PRE + WIN] - sig[r[5] - PRE:r[5] - PRE + WIN].mean())
                                   / (sig[r[5] - PRE:r[5] - PRE + WIN].std() + 1e-6), rtol=1e-4, atol=1e-4)

    def test_bandpass_removes_baseline_drift(self):
        t = np.arange(360 * 10) / 360
        drift = 2 * np.sin(2 * np.pi * 0.1 * t)
        self.assertLess(np.abs(bandpass(drift)[360:-360]).max(), 0.3)


@unittest.skipUnless(os.path.exists("data/mitdb/100.hea"), "MIT-BIH não baixado")
class TestRealRecord(unittest.TestCase):
    def test_record_100(self):
        b = load_record(100)
        self.assertGreater(len(b.y), 2200)       # ~2270 batimentos em 30 min
        self.assertTrue((b.record == 100).all())
        self.assertEqual(int((b.y == CLASSES.index("S")).sum()), 33)  # 33 'A' no registro 100


class TestMetrics(unittest.TestCase):
    def test_binary_view(self):
        r = report([0, 0, 1, 2, 3], [0, 2, 1, 0, 3])
        self.assertAlmostEqual(r["binary"]["sensitivity"], 2 / 3)
        self.assertAlmostEqual(r["binary"]["specificity"], 1 / 2)


if __name__ == "__main__":
    unittest.main()
