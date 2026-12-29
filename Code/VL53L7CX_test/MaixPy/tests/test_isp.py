"""Exercise the actual ST native pipeline with synthetic transport/OTP fixtures.
These are software tests, not physical ranging-accuracy validation.
"""
import ctypes
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from vl53l9_isp import Processor
from api import State


def calibration(offset=0):
    otp = bytearray(2332)
    for start in (0x58, 0xd8):
        for i in range(7): struct.pack_into('<H', otp, start+i*2, 128*(i+1))
    base = 0x6e8-0x5cc
    struct.pack_into('<h', otp, base+4, offset)
    otp[base+0x43c] = 128
    otp[base+0x598:base+0x598+35] = bytes([128]*35)
    otp[base+0x5bb] = 1
    struct.pack_into('<HHB', otp, base+0x5bc, 600, 1000, 88)
    return otp


def raw_frame(amplitude=1000, sequence=1, binning=6):
    cols, rows = {6: (18, 14), 2: (54, 42)}[binning]
    n = cols * rows
    raw = bytearray(n*6+n//2+100)
    for i in range(n):
        struct.pack_into('<H', raw, i*2, 300)
        struct.pack_into('<H', raw, n*2+i*2, amplitude)
        struct.pack_into('<H', raw, n*4+i*2, 10)
    s = len(raw)-100
    struct.pack_into('<I', raw, s, sequence)
    struct.pack_into('<HH', raw, s+52, cols, rows)
    raw[s+56] = 16
    struct.pack_into('<H', raw, s+58, (binning<<6)|(6<<12)|(1<<4))
    struct.pack_into('<I', raw, s+68, 100000)
    for off in [76, 79, 82, 85]: raw[s+off:s+off+3] = (1000).to_bytes(3,'little')
    return raw


class ISPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.library = str(Path(cls.temp.name)/'libtest.so')
        env = dict(os.environ, CC='cc', L9_ISP_OUTPUT=cls.library)
        subprocess.run([sys.executable, str(ROOT/'vl53l9_isp/build.py')], env=env, check=True, capture_output=True)

    @classmethod
    def tearDownClass(cls): cls.temp.cleanup()

    def processor(self, offset=0, **kwargs):
        p = Processor(calibration(offset), library=self.library, **kwargs)
        self.addCleanup(p.close)
        return p

    def test_factory_offsets_and_perpendicular_geometry(self):
        p = self.processor(temporal=False)
        a = p.process(6, raw_frame())
        b = self.processor(offset=10, temporal=False).process(6, raw_frame())
        self.assertTrue(a['calibrated'])
        self.assertEqual(a['raw_distance_mm'], [300]*252)
        center = 6*18+8
        self.assertIsNotNone(a['distance_mm'][center])
        self.assertGreater(a['distance_mm'][center], a['distance_mm'][0])
        self.assertGreaterEqual(b['distance_mm'][center]-a['distance_mm'][center], 8)
        self.assertNotEqual(a['calibration_sha256'], b['calibration_sha256'])

    def test_unused_zero_fov_gain_preserves_factory_processing(self):
        otp = calibration(offset=10)
        # Match the reference fields reported by the connected sensor.
        struct.pack_into('<HHB', otp, 0x11c+0x5bc, 400, 33884, 3)
        def process(blob):
            p = Processor(blob, library=self.library, temporal=False)
            self.addCleanup(p.close)
            return p.process(6, raw_frame())
        expected = process(otp)
        otp[0x11c+0x43c] = 0
        original = bytes(otp)
        actual = process(otp)
        self.assertEqual(bytes(otp), original)
        self.assertTrue(any(d is not None for d in actual['distance_mm']))
        for key in ('distance_mm', 'confidence', 'filter_status', 'reflectance'):
            self.assertEqual(actual[key], expected[key])
        self.assertNotEqual(actual['calibration_sha256'], expected['calibration_sha256'])

    def test_processor_applies_optional_correction_after_factory_processing(self):
        from unittest.mock import patch
        import vl53l9_isp.correction as correction
        p = self.processor(temporal=False, distance_correction=True)
        with patch.object(correction, 'CALIBRATION_SHA256', p.calibration_sha256):
            result = p.process(6, raw_frame())
        self.assertFalse(result['temporal_filter_enabled'])
        self.assertTrue(any(result['correction_applied']))
        self.assertEqual(result['raw_distance_mm'], [300]*252)
        for original, value, applied in zip(result['factory_distance_mm'], result['distance_mm'], result['correction_applied']):
            self.assertEqual((value, applied), correction.correct(original))

    def test_full_resolution_correction_preserves_factory_and_orientation(self):
        from unittest.mock import patch
        import vl53l9_isp.correction as correction
        factory = self.processor(temporal=False, binning=2).process(2, raw_frame(binning=2))
        p = self.processor(temporal=False, binning=2, distance_correction=True)
        with patch.object(correction, 'CALIBRATION_SHA256', p.calibration_sha256):
            result = p.process(2, raw_frame(binning=2))
        self.assertEqual(result['factory_distance_mm'], factory['distance_mm'])
        self.assertEqual(result['raw_distance_mm'], factory['raw_distance_mm'])
        self.assertFalse(result['temporal_filter_enabled'])
        self.assertTrue(any(result['correction_applied']))
        state = State(SimpleNamespace(SENSOR_MODEL='VL53L9CX',VL53L9_BINNING=2,
            TOF_ROTATION=270,TOF_FLIP_H=True,TOF_FLIP_V=True,STALE_AFTER_MS=5000))
        state.publish(result)
        code, frame = state.route('GET','/api/frame')
        self.assertEqual(code, 200)
        for y,row in enumerate(frame['zone_ids']):
            for x,i in enumerate(row):
                for key in ('distance_mm','factory_distance_mm','correction_applied'):
                    self.assertEqual(frame[key][y][x], result[key][i])
        json.dumps(frame, allow_nan=False)

    def test_full_resolution_native_processing_and_orientation(self):
        p = self.processor(temporal=False, binning=2)
        result = p.process(2, raw_frame(binning=2))
        self.assertEqual((result['rows'], result['cols']), (42,54))
        self.assertEqual(len(result['distance_mm']), 2268)
        self.assertFalse(result['temporal_filter_enabled'])
        self.assertNotIn('distance_correction', result)
        center = 20*54+26
        self.assertIsNotNone(result['distance_mm'][center])
        self.assertGreater(result['distance_mm'][center], result['distance_mm'][0])
        shifted = self.processor(offset=10, temporal=False, binning=2).process(2, raw_frame(binning=2))
        self.assertGreaterEqual(shifted['distance_mm'][center]-result['distance_mm'][center],8)
        state = State(SimpleNamespace(SENSOR_MODEL='VL53L9CX',VL53L9_BINNING=2,
            TOF_ROTATION=270,TOF_FLIP_H=True,TOF_FLIP_V=True,STALE_AFTER_MS=5000))
        state.publish(result)
        code, frame = state.route('GET','/api/frame')
        self.assertEqual(code,200)
        self.assertEqual((frame['rows'],frame['cols']),(54,42))
        for y,row in enumerate(frame['zone_ids']):
            for x,i in enumerate(row):
                for key in ('distance_mm','raw_distance_mm','filter_status','confidence'):
                    self.assertEqual(frame[key][y][x],result[key][i])
        json.dumps(frame, allow_nan=False)
        bad=raw_frame(binning=2);struct.pack_into('<H',bad,len(bad)-100+52,18)
        with self.assertRaises(OSError): p.process(2,bad)
        bad=raw_frame(binning=2);bad[2268*6]=7
        with self.assertRaises(OSError): p.process(2,bad)
        with self.assertRaises(ValueError): p.process(6,raw_frame())
        with self.assertRaises(ValueError): self.processor(binning=4)

    def test_low_signal_is_invalid_and_json_safe(self):
        a = self.processor(temporal=False).process(6, raw_frame(amplitude=0))
        self.assertTrue(any(v is None for v in a['distance_mm']))
        self.assertTrue(any(v != 0 for v in a['filter_status']))
        json.dumps(a, allow_nan=False)

    def test_bad_calibration_and_frame_metadata_rejected(self):
        with self.assertRaises(ValueError): Processor(bytes(2332), library=self.library)
        otp = calibration(); struct.pack_into('<H', otp, 0x11c+0x5bc, 0)
        with self.assertRaisesRegex(ValueError, 'amp_distance=0'):
            Processor(otp, library=self.library)
        otp = calibration(); struct.pack_into('<H', otp, 0x58+4, 0)
        with self.assertRaisesRegex(ValueError, r'DSS\[2\].*short=0'):
            Processor(otp, library=self.library)
        p = self.processor()
        with self.assertRaises(ValueError): p.process(4, bytes(3844))
        for offset, value in [(1638+52, 54), (1512, 7), (1638+62, 16)]:
            r = raw_frame(); r[offset] = value
            with self.assertRaises(OSError): p.process(6, r)
        p.close()
        with self.assertRaises(RuntimeError): p.process(6, raw_frame())

    def test_maps_remain_registered_after_orientation(self):
        result = self.processor(temporal=False).process(6, raw_frame())
        state = State(SimpleNamespace(SENSOR_MODEL='VL53L9CX', VL53L9_BINNING=6,
                        TOF_ROTATION=270, TOF_FLIP_H=True, TOF_FLIP_V=True, STALE_AFTER_MS=5000))
        state.publish(result)
        code, frame = state.route('GET','/api/frame')
        self.assertEqual(code, 200)
        self.assertEqual((frame['rows'],frame['cols']),(18,14))
        for y,row in enumerate(frame['zone_ids']):
            for x,i in enumerate(row):
                for key in ('distance_mm','raw_distance_mm','confidence','filter_status','reflectance'):
                    self.assertEqual(frame[key][y][x],result[key][i])
        bad = dict(result, filter_status=[1]*252)
        with self.assertRaises(ValueError): state.publish(bad)
        self.assertEqual(state.frame['sequence'],1)

    def test_application_reads_otp_before_start_and_publishes_processed_frame(self):
        import asyncio
        import importlib.util
        from unittest.mock import Mock, patch
        import config
        import vl53l9
        import vl53l9_isp
        spec = importlib.util.spec_from_file_location('factory_sample', ROOT/'main.py')
        app = importlib.util.module_from_spec(spec); spec.loader.exec_module(app)
        events = []
        dev = Mock()
        dev.get_calibration.side_effect = lambda: events.append('otp') or calibration()
        dev.start.side_effect = lambda: events.append('start')
        dev.read_raw.return_value = (6, raw_frame())
        processor = self.processor(temporal=False)
        async def cancel(_): raise asyncio.CancelledError()
        with patch.object(config, 'SENSOR_MODEL', 'VL53L9CX'), \
             patch.object(config, 'VL53L9_PROCESSING', 'factory'), \
             patch.object(config, 'VL53L9_BINNING', 6), \
             patch.object(vl53l9, 'VL53L9', return_value=dev), \
             patch.object(vl53l9_isp, 'Processor', wraps=Processor) as constructor, \
             patch.object(app, 'open_i2c'), patch.object(app, 'enable_sensor'), \
             patch.object(app, 'require_sensor_address'), \
             patch.object(app.asyncio, 'sleep', side_effect=cancel), patch('builtins.print'):
            constructor.SUPPORTED_BINNINGS = Processor.SUPPORTED_BINNINGS
            constructor.return_value = processor
            state = State(config)
            with self.assertRaises(asyncio.CancelledError): asyncio.run(app.sample(state))
        self.assertEqual(events, ['otp', 'start'])
        self.assertTrue(state.frame['calibrated'])
        self.assertIsNone(processor.handle)
        dev.read_depth.assert_not_called()
        dev.stop.assert_called_once()
