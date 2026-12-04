import sys
from pathlib import Path
import unittest
from types import SimpleNamespace
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from vl53l9_isp.correction import correct, apply, KNOTS, CALIBRATION_SHA256
from api import State

class CorrectionTests(unittest.TestCase):
    def test_knots_interpolation_and_boundaries(self):
        for x,y in KNOTS: self.assertEqual(correct(x), (int(y), True))
        self.assertEqual(correct(225.75), (212, True))  # Halfway between the 200/225 reference knots.
        self.assertEqual(correct(None), (None, False))
        for v in (0,158,308,9000): self.assertEqual(correct(v),(v,False))
        with self.assertRaises(ValueError): correct(float('nan'))
        mapped=[correct(x)[0] for x in range(159,308)]
        self.assertEqual(mapped, sorted(mapped))

    def test_preservation_profile_and_api_orientation(self):
        distances=([239, None, 400]*84)
        f=dict(sensor='VL53L9CX',rows=14,cols=18,distance_mm=distances[:],
               ranging_step=[0]*252, calibrated=True,distance_kind='perpendicular',
               confidence_available=True,confidence=[1.]*252,filter_status=[0]*252,
               reflectance=[1.]*252,raw_distance_mm=[242]*252,
               calibration_sha256=CALIBRATION_SHA256,temporal_filter_enabled=False)
        apply(f)
        self.assertEqual(f['factory_distance_mm'],distances)
        self.assertEqual(f['distance_mm'][:3],[225,None,400])
        self.assertEqual(f['correction_applied'][:3],[True,False,False])
        state=State(SimpleNamespace(SENSOR_MODEL='VL53L9CX',VL53L9_BINNING=6,
                    TOF_ROTATION=270,TOF_FLIP_H=True,TOF_FLIP_V=True,STALE_AFTER_MS=5000))
        state.publish(f)
        code,out=state.route('GET','/api/frame');self.assertEqual(code,200)
        self.assertFalse(out['temporal_filter_enabled'])
        for y,row in enumerate(out['zone_ids']):
            for x,i in enumerate(row):
                for k in ('distance_mm','factory_distance_mm','correction_applied'):
                    self.assertEqual(out[k][y][x],f[k][i])
        bad=dict(f,calibration_sha256='wrong')
        with self.assertRaises(ValueError): apply(bad)
        bad=dict(f,correction_applied=[False]*252)
        with self.assertRaises(ValueError): state.publish(bad)

    def test_54_frozen_formula_and_no_extrapolation(self):
        # Independent 247.5mm check had a factory ROI median of 262mm.
        self.assertEqual(correct(262, 2), (246, True))
        self.assertEqual(correct(228.75, 2), (211, True))
        self.assertEqual(correct(323.5, 2), (311, True))
        for value in (None, 0, 228, 324, 9000):
            self.assertEqual(correct(value, 2), (value, False))
        for value in (float('nan'), float('inf')):
            with self.assertRaises(ValueError): correct(value, 2)
        with self.assertRaises(ValueError): correct(262, 4)
        f=dict(binning=2,rows=42,cols=54,calibration_sha256=CALIBRATION_SHA256,
               distance_mm=[262,None,228,324]*567)
        apply(f)
        self.assertEqual(f['factory_distance_mm'][:4], [262,None,228,324])
        self.assertEqual(f['distance_mm'][:4], [246,None,228,324])
        self.assertEqual(f['correction_applied'][:4], [True,False,False,False])
        self.assertEqual(f['distance_correction']['method'], 'scale-offset')
        with self.assertRaises(ValueError): apply(f)
        with self.assertRaises(ValueError):
            apply(dict(binning=2,rows=42,cols=54,calibration_sha256='wrong',distance_mm=[262]*2268))
