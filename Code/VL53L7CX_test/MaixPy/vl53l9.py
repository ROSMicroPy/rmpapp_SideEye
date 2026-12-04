"""VL53L9/VL53L9CX core driver for MaixPy (Python 3), I2C transport.

Port of STMicroelectronics' VL53L9 core 1.0.0, firmware patch 0.17.
Copyright (c) 2026 STMicroelectronics. All rights reserved.
BSD-3-Clause: see vl53l9_data/LICENSE.md and VL53L9.md for provenance.
Returns raw, uncalibrated radial depth; ST's ISP is a separate library.
All calls must be serialized by the caller. Construction requires a reset sensor.
"""
import hashlib
import math
import struct
import time

DRIVER_VERSION = 'maixpy-vl53l9-3'
SHORT, LONG = 0, 1
SYNC_SLAVE, SYNC_MANUAL, SYNC_AUTONOMOUS = 0, 1, 2
VDDA_2V8, VDDA_3V3 = 0, 1
VDDIO_1V2, VDDIO_1V8 = 0, 1
# binning: (raw columns, raw rows, output rows, first output row)
_LAYOUTS = {2: (54, 42, 42, 0), 4: (24, 24, 20, 2),
            6: (18, 14, 14, 0), 8: (12, 10, 10, 0),
            12: (8, 8, 6, 1), 24: (4, 4, 4, 0)}
_BLANKING = ((296, 116, 26, 20, 18, 18, 0),
             (296, 116, 54, 20, 0, 20, 0))
_RATIOS = ((100, 200, 400, 615, 1231, 1231, 100),
           (100, 200, 308, 615, 0, 615, 100))
_PATCH_SIZE = 9865
_PATCH_SHA256 = '09ad32f8f20b226b1544169a632e2cebc0081d8846892e685c9e8d8f3313c2cf'


def _integer(value, low, high, name):
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ValueError('%s must be an integer in %d..%d' % (name, low, high))
    return value


def _context(value):
    return _integer(value, 0, 1, 'context')


def _layout(binning):
    _integer(binning, 2, 24, 'binning')
    if binning not in _LAYOUTS:
        raise ValueError('Supported binnings: 2, 4, 6, 8, 12, 24')
    return _LAYOUTS[binning]


def raw_buffer_size(binning):
    cols, rows, _, _ = _layout(binning)
    return cols * rows * 6 + cols * rows // 2 + 100


class VL53L9:
    """Boot a reset device using the breakout's actual clock and supply settings.

    ext_clock_hz is the physical AP_CLK frequency, not the I2C clock.
    vdda and vddio use the constants above. No GPIO/clock generation is implicit.
    """
    def __init__(self, i2c, *, ext_clock_hz, vdda, vddio, address=0x29,
                 data_dir=None, chunk_size=256):
        _integer(address, 8, 0x77, '7-bit address')
        _integer(ext_clock_hz, 6000000, 27000000, 'AP_CLK frequency')
        _integer(vdda, 0, 1, 'vdda')
        _integer(vddio, 0, 1, 'vddio')
        _integer(chunk_size, 4, 4096, 'chunk_size')
        if chunk_size % 4:
            raise ValueError('chunk_size must be a multiple of four')
        self.i2c, self.address, self.chunk_size = i2c, address, chunk_size
        self.running = False
        if data_dir is None:
            prefix = __file__.rsplit('/', 1)[0] + '/' if '/' in __file__ else ''
            data_dir = prefix + 'vl53l9_data'
        self.data_dir = str(data_dir).rstrip('/')
        # Verify before any I2C writes; stream both verification and upload.
        with open(self.data_dir + '/firmware.bin', 'rb') as source:
            digest, size = hashlib.sha256(), 0
            while True:
                block = source.read(chunk_size)
                if not block:
                    break
                digest.update(block)
                size += len(block)
            if size != _PATCH_SIZE or digest.hexdigest() != _PATCH_SHA256:
                raise OSError('Invalid VL53L9 firmware patch (expected 0.17)')
            self._wait_state(1, 100)
            if self.device_id() != 0x53334c39:
                raise OSError('VL53L9 not detected')
            self._put(0x042c, ext_clock_hz, 'I')
            self._put(0x0439, vddio)
            self._put(0x0438, vdda)
            source.seek(0)
            for offset in range(0, _PATCH_SIZE, chunk_size):
                block = source.read(min(chunk_size, _PATCH_SIZE - offset))
                if len(block) != min(chunk_size, _PATCH_SIZE - offset):
                    raise OSError('Truncated VL53L9 firmware patch')
                self._write(0x1800 + offset, block)
        self._put(0x0430, 1)
        self._command(1, 71)
        self._wait_state(2, 100)
        if self._read(0x000c, 2) != b'\x11\x00':
            raise OSError('Unexpected VL53L9 firmware revision (expected 0.17)')
        self._defaults()

    def _write(self, register, data):
        for offset in range(0, len(data), self.chunk_size):
            chunk = bytes(data[offset:offset + self.chunk_size])
            count = self.i2c.writeto_mem(self.address, register + offset, chunk,
                                       mem_addr_size=16, mem_addr_le=False)
            if count != len(chunk):
                raise OSError('VL53L9 I2C write failed at 0x%04x' % (register + offset))

    def _read(self, register, size):
        result = bytearray()
        for offset in range(0, size, self.chunk_size):
            length = min(self.chunk_size, size - offset)
            data = self.i2c.readfrom_mem(self.address, register + offset, length,
                                       mem_addr_size=16, mem_addr_le=False)
            if data is None or len(data) != length:
                raise OSError('VL53L9 I2C read failed at 0x%04x' % (register + offset))
            result.extend(data)
        return result

    def _put(self, register, value, fmt='B'):
        self._write(register, struct.pack('<' + fmt, value))

    def _get(self, register, fmt='B'):
        return struct.unpack('<' + fmt, self._read(register, struct.calcsize(fmt)))[0]

    def _wait_state(self, state, timeout_ms):
        deadline = time.monotonic() + timeout_ms / 1000
        while self._get(0x008c) != state:
            if time.monotonic() >= deadline:
                raise OSError('VL53L9 state timeout; reset/XSHUT required')
            time.sleep(0.001)

    def _require_state(self, state):
        if self._get(0x008c) != state:
            raise OSError('VL53L9 requires state %d (2=standby, 3=streaming)' % state)

    def _command(self, command, timeout_ms):
        self._put(0x0400, command)
        deadline = time.monotonic() + timeout_ms / 1000
        while self._get(0x0400):
            if time.monotonic() >= deadline:
                raise OSError('VL53L9 command 0x%02x timed out' % command)
            time.sleep(0.001)
        error = self._get(0x008d)
        if error:
            raise OSError('VL53L9 command 0x%02x failed: %d' % (command, error))

    def _defaults(self):
        channels = (((1, 3, 5, 11, 9, 9, 0), (2, 4, 6, 12, 10, 10, 0)),
                    ((1, 3, 13, 11, 0, 11, 0), (2, 4, 14, 12, 0, 12, 0)))
        for context in (SHORT, LONG):
            base = 0x04cc + context * 0x80
            self._write(base + 2, bytes(channels[context][0]))
            self._write(base + 10, bytes(channels[context][1]))
            self._write(base + 20, struct.pack('<7H', *_BLANKING[context]))
            self._write(base + 35, bytes((31, 31, 31, 31, 31, 31, 0)))
        self._put(0x0484, 1)  # I3C register-memory output also works over I2C.
        self._put(0x048a, 1)
        for reg in (0x05d8, 0x0658):
            self._put(reg, 656, 'I')
        for reg in (0x05e4, 0x0664):
            self._put(reg, 12)
        self._put(0x0498, 1, 'H')
        self._put(0x049a, 5, 'H')
        self._put(0xd520, (self._get(0xd520, 'I') & ~0x0f000000) | 0x04000000, 'I')
        # Retain the upstream read here; set_context explicitly writes the scale.
        self._get(0xd524, 'I')

    def device_id(self):
        return self._get(0, 'I')

    def set_context(self, context):
        _context(context)
        self._require_state(2)
        self._put(0x0498, 1 if context == SHORT else -8, 'h')
        self._put(0x049a, 5 if context == SHORT else -1, 'h')
        self._put(0xd524, ((256 if context == SHORT else 683) << 16) | 2048, 'I')
        self._put(0x047a, context)

    def get_context(self):
        return _context(self._get(0x047a) & 3)

    def set_binning(self, context, binning):
        _context(context)
        cols, _, rows, y = _layout(binning)
        self._require_state(2)
        self._put(0x04c4 + context * 4, binning)
        self._put(0x04c5 + context * 4, 2 if context == SHORT else 1)
        self._put(0x047d, 0 if binning in (4, 12, 24) else 1)
        crop = (1 << 24) | (y << 18) | (rows << 6) | cols if y else 0
        self._put(0x04a4, crop, 'I')

    def get_binning(self, context):
        _context(context)
        return self._get(0x04c4 + context * 4)

    def set_exposure(self, context, exposure_ms):
        _context(context)
        _integer(exposure_ms, 1, 30, 'exposure_ms')
        ratios, blanking = _RATIOS[context], _BLANKING[context]
        base = 500000 * exposure_ms // sum((64 + b) * r for b, r in zip(blanking, ratios))
        self._write(0x0504 + context * 0x80,
                    struct.pack('<7I', *(base * r & 0xffffff for r in ratios)))

    def get_exposure(self, context):
        _context(context)
        shots = [self._get(0x0504 + context * 0x80 + 4 * i, 'I') for i in range(7)]
        return math.ceil(sum(2 * (64 + b) * s / 1000000 for b, s in zip(_BLANKING[context], shots)))

    def set_frame_period(self, period_us):
        _integer(period_us, 10000, 1000000, 'period_us')
        self._require_state(2)
        self._put(0x0480, period_us, 'I')

    def get_frame_period(self):
        return self._get(0x0480, 'I')

    def set_sync_mode(self, mode):
        _integer(mode, 0, 2, 'sync mode')
        self._require_state(2)
        self._put(0x047c, mode)

    def set_power_mode(self, mode):
        _integer(mode, 0, 2, 'power mode')
        self._require_state(2)
        self._put(0x048c, mode)

    def configure(self, binning=8, context=SHORT, exposure_ms=5,
                  period_us=100000, sync_mode=SYNC_AUTONOMOUS):
        """Configure a single context in standby. Default output is 12 x 10."""
        # Validate the complete request before changing anything.
        _layout(binning)
        _context(context)
        _integer(exposure_ms, 1, 30, 'exposure_ms')
        _integer(period_us, 10000, 1000000, 'period_us')
        _integer(sync_mode, 0, 2, 'sync mode')
        self.set_context(context)
        self.set_binning(context, binning)
        self.set_exposure(context, exposure_ms)
        self.set_frame_period(period_us)
        self.set_sync_mode(sync_mode)

    def start(self):
        self._require_state(2)
        if self._get(0x0484) & 1 != 1:
            raise OSError('VL53L9 Python driver requires I2C/I3C memory output')
        self._command(2, 200)
        self._wait_state(3, 200)
        self.running = True

    def stop(self):
        self._require_state(3)
        self._command(3, 14)
        self._wait_state(2, 100)
        self.running = False

    def trigger_frame(self):
        self._require_state(3)
        if self._get(0x047c) & 3 != SYNC_MANUAL:
            raise OSError('VL53L9 trigger requires manual sync mode')
        self._command(5, 30)

    def data_ready(self):
        return bool(self._get(0x008e) & 1)

    def get_calibration(self):
        """Return ST's 2332-byte calibration block for a separate ISP pipeline."""
        self._require_state(2)
        self._command(7, 5)
        try:
            return bytes(self._read(0x05cc, 2332))
        finally:
            self._command(8, 5)

    def get_status(self):
        return {'fsm': self._get(0x008c), 'command_error': self._get(0x008d),
                'firmware_error': self._get(0x0064, 'H'), 'error': self._get(0x0066),
                'laser_driver': [self._get(0x0067 + i) for i in range(5)]}

    def discard_frame(self):
        self._require_state(3)
        self._command(6, 30)

    def read_raw(self):
        """Return (binning, bytes) in ST core layout, or None if not ready.

        Layout: depth, amplitude, ambient, packed DSS, 100-byte status.
        A failed read is never acknowledged. Stop/reset after persistent errors.
        """
        self._require_state(3)
        if not self.data_ready():
            return None
        context = self.get_context()
        binning = self.get_binning(context)
        cols, rows, _, _ = _layout(binning)
        count = cols * rows
        frame = self._read(0x1800, count * 6)
        self._command(10, 5)
        try:
            frame.extend(self._read(0x1800, count // 2))
        finally:
            self._command(11, 5)
        frame.extend(self._read(0x0028, 100))
        self._command(6, 30)
        return binning, bytes(frame)

    def read_depth(self):
        """Read depth and status only, retaining cropping and error checks.

        No amplitude, ambient or DSS transfers. ACK only after both reads and
        validation succeed. Distances remain uncalibrated radial millimeters.
        """
        self._require_state(3)
        if not self.data_ready():
            return None
        binning = self.get_binning(self.get_context())
        cols, rows, _, _ = _layout(binning)
        depth = self._read(0x1800, cols * rows * 2)
        status = self._read(0x0028, 100)
        frame = decode_depth(binning, depth, status)
        self._command(6, 30)
        return frame

    def read(self):
        """Decode/crop raw maps; distances are uncalibrated radial millimeters.

        No target validity/confidence is inferred. The depth MSB is a ranging
        step flag, NOT an invalid-distance bit (ST TN1641 section 2.3).
        """
        result = self.read_raw()
        return None if result is None else decode_frame(*result)


def decode_depth(binning, depth, status):
    """Decode a depth map and its complete 100-byte ST status block."""
    cols, raw_rows, rows, y = _layout(binning)
    count = cols * raw_rows
    if len(depth) != count * 2 or len(status) != 100:
        raise ValueError('Incorrect VL53L9 depth/status length')
    firmware_error = struct.unpack_from('<H', status, 60)[0]
    if firmware_error or status[62] or any(status[63:68]):
        names = ('VHV_OVERVOLTAGE', 'VHV_UNDERVOLTAGE', 'SPAD_SUPPLY_OVERLOAD',
                 'I_LIMIT', 'SOF_OUTSIDE_BLANKING', 'PLL_LOCK', 'REF_ARRAY', 'FW_ERROR')
        flags = '|'.join(name for bit, name in enumerate(names) if status[62] & (1 << bit)) or 'none'
        raise OSError('VL53L9 frame error: firmware=0x%04x status=0x%02x (%s) LDD=%s' %
                      (firmware_error, status[62], flags, status[63:68].hex()))
    first, last = y * cols, (y + rows) * cols
    values = struct.unpack_from('<%dH' % count, depth)[first:last]
    return {'sensor': 'VL53L9CX', 'sequence': struct.unpack_from('<I', status)[0],
            'rows': rows, 'cols': cols, 'binning': binning,
            'calibrated': False, 'distance_mm': [v & 0x7fff for v in values],
            'ranging_step': [v >> 15 for v in values],
            'status_raw': bytes(status)}


def decode_frame(binning, raw):
    """Decode all raw maps using the same depth/status validation."""
    cols, raw_rows, rows, y = _layout(binning)
    count = cols * raw_rows
    if len(raw) != raw_buffer_size(binning):
        raise ValueError('Incorrect VL53L9 frame length')
    frame = decode_depth(binning, raw[:count * 2], raw[-100:])
    first, last = y * cols, (y + rows) * cols
    dss = raw[count * 6:count * 6 + count // 2]
    frame.update({
        'amplitude_raw': list(struct.unpack_from('<%dH' % count, raw, count * 2)[first:last]),
        'ambient_raw': list(struct.unpack_from('<%dH' % count, raw, count * 4)[first:last]),
        'dss_index': [(dss[i // 2] >> (4 * (i % 2))) & 15 for i in range(first, last)]})
    return frame


VL53L9CX = VL53L9
