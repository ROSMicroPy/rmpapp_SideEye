"""Native ST factory-calibrated ISP. Missing library/OTP fails closed, never raw fallback."""
import ctypes
import hashlib
import math
from pathlib import Path
from vl53l9 import decode_frame


class Processor:
    SUPPORTED_BINNINGS = {2: (42, 54), 6: (14, 18)}

    def __init__(self, calibration, *, temporal=True, cover_glass=False, library=None, distance_correction=False, binning=6):
        if binning not in self.SUPPORTED_BINNINGS:
            raise ValueError("Factory ISP supports binning 2 (54x42) or 6 (18x14)")
        self.binning = binning
        self.rows, self.cols = self.SUPPORTED_BINNINGS[binning]
        self.zones = self.rows * self.cols
        self.raw_size = self.zones * 6 + self.zones // 2 + 100
        if len(calibration) != 2332 or len(set(calibration)) < 2:
            raise ValueError('Invalid VL53L9 factory calibration block')
        path = Path(library) if library else Path(__file__).with_name('libsideeye_l9.so')
        try:
            self.lib = ctypes.CDLL(str(path))
        except OSError as exc:
            raise OSError('Build vl53l9_isp/libsideeye_l9.so for the MaixCAM CPU before enabling factory processing: '+str(exc)) from exc
        u8p = ctypes.POINTER(ctypes.c_ubyte)
        try:
            create = self.lib.l9_create_v2
        except AttributeError as exc:
            raise OSError('Upload the updated vl53l9_isp/libsideeye_l9.so with 54x42 support using Run Project') from exc
        create.argtypes = [u8p, ctypes.c_uint, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
        create.restype = ctypes.c_void_p
        self.lib.l9_destroy.argtypes = [ctypes.c_void_p]
        self.lib.l9_destroy.restype = None
        self.lib.l9_process.argtypes = [ctypes.c_void_p, u8p, ctypes.c_uint,
                                      ctypes.POINTER(ctypes.c_float), ctypes.POINTER(ctypes.c_uint),
                                      ctypes.POINTER(ctypes.c_float)]
        self.lib.l9_process.restype = ctypes.c_int
        otp = (ctypes.c_ubyte * len(calibration)).from_buffer_copy(calibration)
        self.handle = create(otp, len(calibration), int(temporal), int(cover_glass), binning)
        if not self.handle:
            try:
                self.lib.l9_last_error.argtypes = []
                self.lib.l9_last_error.restype = ctypes.c_char_p
                detail = self.lib.l9_last_error().decode('utf-8', errors='replace')
            except AttributeError:
                detail = 'upload the updated vl53l9_isp/libsideeye_l9.so for detailed diagnostics'
            raise ValueError('ST ISP initialization rejected factory calibration/configuration: ' + detail)
        self.calibration_sha256 = hashlib.sha256(calibration).hexdigest()
        self.temporal = bool(temporal)
        self.distance_correction = bool(distance_correction)
        self.xy = (ctypes.c_float * (self.zones * 4))()
        self.status = (ctypes.c_uint * self.zones)()
        self.reflectance = (ctypes.c_float * self.zones)()

    def close(self):
        if self.handle:
            self.lib.l9_destroy(self.handle)
            self.handle = None

    def process(self, binning, raw):
        if not self.handle:
            raise RuntimeError('ISP is closed')
        if binning != self.binning or len(raw) != self.raw_size:
            raise ValueError('ISP frame does not match configured binning %s/full raw size %s' % (self.binning, self.raw_size))
        frame = decode_frame(binning, raw)  # Checks complete sensor error status first.
        source = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
        code = self.lib.l9_process(self.handle, source, len(raw), self.xy, self.status, self.reflectance)
        if code:
            raise OSError('ST VL53L9 processing failed: %s' % code)
        depth, confidence, flags, reflectance = [], [], [], []
        for i in range(self.zones):
            z, conf = float(self.xy[4*i+2]), float(self.xy[4*i+3])
            flag = int(self.status[i])
            good = flag == 0 and math.isfinite(z) and 0 < z <= 32767 and math.isfinite(conf)
            depth.append(round(z) if good else None)
            confidence.append(conf if math.isfinite(conf) else None)
            flags.append(flag)
            refl = float(self.reflectance[i])
            reflectance.append(refl if math.isfinite(refl) else None)
        frame = {'sensor': 'VL53L9CX', 'rows': self.rows, 'cols': self.cols, 'binning': binning,
                'sequence': frame['sequence'], 'distance_mm': depth,
                'raw_distance_mm': frame['distance_mm'], 'ranging_step': frame['ranging_step'],
                'calibrated': True, 'distance_kind': 'perpendicular', 'confidence_available': True,
                'confidence': confidence, 'filter_status': flags, 'reflectance': reflectance,
                'processing': 'st-transform-1.5.0', 'calibration_sha256': self.calibration_sha256}
        frame['temporal_filter_enabled'] = self.temporal
        if self.distance_correction:
            from .correction import apply
            return apply(frame)
        return frame
