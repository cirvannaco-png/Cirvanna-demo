import unittest
import numpy as np
from tools.model_evaluation.twin_geometry.evaluate import measurement_metrics,surface_metrics,mean_dict

class TwinGeometryEvaluationTests(unittest.TestCase):
    def test_measurement_metrics_use_all_samples(self):
        r=measurement_metrics([100.,110.,120.],[102.,100.,132.])
        self.assertEqual(r["sample_count"],3)
        self.assertAlmostEqual(r["mae_mm"],8.)
        self.assertAlmostEqual(r["median_absolute_error_mm"],10.)
        self.assertAlmostEqual(r["bias_mm"],4./3.)
    def test_surface_metrics_use_registered_vertices(self):
        r=surface_metrics([[0,0,0],[0,0,3]],[[0,0,1],[0,0,5]])
        self.assertAlmostEqual(r["mean_vertex_error_mm"],1.5)
        self.assertAlmostEqual(r["max_vertex_error_mm"],2.)
    def test_rejects_incompatible_meshes(self):
        with self.assertRaisesRegex(ValueError,"identical Nx3"):
            surface_metrics(np.zeros((3,3)),np.zeros((4,3)))
    def test_rejects_empty_split(self):
        with self.assertRaisesRegex(ValueError,"empty"): mean_dict([])
if __name__=="__main__": unittest.main()
