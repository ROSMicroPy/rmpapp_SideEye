import ctypes
import hashlib
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from vl53l9 import VL53L9, decode_frame, raw_buffer_size


class Bus:
    def __init__(self):
        self.memory = bytearray(65536)
        self.memory[:4] = struct.pack('<I', 0x53334c39)
        self.memory[0x8c] = 1
        self.trace = []
        self.mapped = False
        self.dss = bytes(1134)

    def scan(self):
        return [0x29, 0x55, 0x5d]

    def writeto_mem(self, addr, reg, data, **kwargs):
        assert addr == 0x29 and kwargs == dict(mem_addr_size=16, mem_addr_le=False)
        self.trace.append(('w', reg, bytes(data)))
        self.memory[reg:reg+len(data)] = data
        if reg == 0x400:
            cmd = data[0]
            if cmd == 1:
                self.memory[0xc:0xe] = b'\x11\x00'
                self.memory[0x8c] = 2
            if cmd == 2: self.memory[0x8c] = 3
            if cmd == 3: self.memory[0x8c] = 2
            if cmd == 6: self.memory[0x8e] = 0
            if cmd == 10: self.mapped = True
            if cmd == 11: self.mapped = False
            self.memory[reg] = 0
        return len(data)

    def readfrom_mem(self, addr, reg, size, **kwargs):
        assert addr == 0x29 and kwargs == dict(mem_addr_size=16, mem_addr_le=False)
        data = (self.dss[reg-0x1800:reg-0x1800+size] if self.mapped and reg >= 0x1800
                else bytes(self.memory[reg:reg+size]))
        self.trace.append(('r', reg, bytes(data)))
        return data


def sensor(bus):
    return VL53L9(bus, ext_clock_hz=24000000, vdda=0, vddio=1)


class VL53L9Tests(unittest.TestCase):
    def test_patch_and_transfer_errors(self):
        bus = Bus()
        dev = sensor(bus)
        firmware = (ROOT/'vl53l9_data/firmware.bin').read_bytes()
        self.assertEqual(bus.memory[0x1800:0x1800+len(firmware)], firmware)
        self.assertEqual(hashlib.sha256(firmware).hexdigest(),
                         '09ad32f8f20b226b1544169a632e2cebc0081d8846892e685c9e8d8f3313c2cf')
        for result in (None, b'', b'\0'):
            with patch.object(bus, 'readfrom_mem', return_value=result), self.assertRaises(OSError):
                dev._read(0, 4)
        for result in (None, -1, 0, 3):
            with patch.object(bus, 'writeto_mem', return_value=result), self.assertRaises(OSError):
                dev._write(0, b'1234')

    def test_bad_patch_rejected_before_io(self):
        with tempfile.TemporaryDirectory() as path:
            (Path(path)/'firmware.bin').write_bytes(bytes(9865))
            bus = Bus()
            with self.assertRaises(OSError):
                VL53L9(bus, ext_clock_hz=24000000, vdda=0, vddio=1, data_dir=path)
            self.assertEqual(bus.trace, [])

    def test_configuration_validation_and_timeouts(self):
        bus = Bus(); dev = sensor(bus)
        for kwargs in ({'binning': 3}, {'context': 2}, {'exposure_ms': 0},
                       {'period_us': 9999}, {'sync_mode': 3}, {'binning': True}):
            bus.trace.clear()
            with self.assertRaises(ValueError): dev.configure(**kwargs)
            self.assertEqual(bus.trace, [])
        with patch.object(dev, '_get', return_value=1), patch('vl53l9.time.monotonic', side_effect=[0, 1]):
            with self.assertRaisesRegex(OSError, 'timed out'): dev._command(6, 30)
        bus.memory[0x8d] = 4
        with self.assertRaisesRegex(OSError, 'failed: 4'): dev._command(6, 30)

    def test_raw_read_failure_unmaps_without_ack(self):
        bus = Bus(); dev = sensor(bus); dev.configure(); dev.start()
        bus.memory[0x8e] = 1
        original = bus.readfrom_mem
        def fail(addr, reg, size, **kwargs):
            if bus.mapped and reg == 0x1800: return b''
            return original(addr, reg, size, **kwargs)
        with patch.object(bus, 'readfrom_mem', side_effect=fail), self.assertRaises(OSError): dev.read()
        self.assertFalse(bus.mapped)
        self.assertEqual(bus.memory[0x8e], 1)
        self.assertNotIn(('w', 0x400, b'\x06'), bus.trace)

    def test_decode_all_layouts_and_step_bit(self):
        for binning, cols, raw_rows, rows, y in ((2,54,42,42,0),(4,24,24,20,2),
                (6,18,14,14,0),(8,12,10,10,0),(12,8,8,6,1),(24,4,4,4,0)):
            n = cols * raw_rows
            raw = (struct.pack('<%dH' % n, *(0x8000 | i for i in range(n))) +
                   struct.pack('<%dH' % n, *range(n)) * 2 + bytes([0x21]) * (n//2) + bytes(100))
            self.assertEqual(len(raw), raw_buffer_size(binning))
            frame = decode_frame(binning, raw)
            self.assertEqual(frame['distance_mm'], list(range(y*cols,(y+rows)*cols)))
            self.assertEqual(frame['ranging_step'], [1]*(cols*rows))
            self.assertEqual(frame['dss_index'], [1,2]*(cols*rows//2))
            self.assertFalse(frame['calibrated'])
            bad = bytearray(raw); bad[-38] = 1
            with self.assertRaises(OSError): decode_frame(binning, bad)
            with self.assertRaises(ValueError): decode_frame(binning, raw[:-1])

    def test_depth_only_matches_full_decode_and_skips_unused_transfers(self):
        for binning in (2, 4, 6, 8, 12, 24):
            with self.subTest(binning=binning):
                bus = Bus(); dev = sensor(bus); dev.configure(binning=binning); dev.start()
                count = (raw_buffer_size(binning) - 100) * 2 // 13
                depth = struct.pack('<%dH' % count, *(i | (0x8000 if i % 2 else 0) for i in range(count)))
                status = struct.pack('<I', 42) + bytes(96)
                bus.memory[0x1800:0x1800+len(depth)] = depth
                bus.memory[0x28:0x28+100] = status
                bus.memory[0x8e] = 1
                bus.trace.clear()
                frame = dev.read_depth()
                full = decode_frame(binning, depth + bytes(count*4 + count//2) + status)
                self.assertEqual(frame, {k: v for k, v in full.items()
                                        if k not in ('amplitude_raw', 'ambient_raw', 'dss_index')})
                map_reads = [e for e in bus.trace if e[0] == 'r' and e[1] >= 0x1800]
                self.assertEqual(sum(len(e[2]) for e in map_reads), count*2)
                self.assertTrue(all(reg + len(data) <= 0x1800 + count*2 for _, reg, data in map_reads))
                writes = [e for e in bus.trace if e[0] == 'w']
                self.assertEqual(writes, [('w', 0x400, b'\x06')])
                self.assertEqual(bus.memory[0x8e], 0)
                bus.trace.clear()
                self.assertIsNone(dev.read_depth())
                self.assertFalse(any(e[0] == 'w' or e[1] >= 0x1800 for e in bus.trace))

    def test_depth_only_does_not_ack_failed_or_error_marked_frames(self):
        for failure in ('depth', 'status', 'sensor'):
            with self.subTest(failure=failure):
                bus = Bus(); dev = sensor(bus); dev.configure(binning=2); dev.start()
                bus.memory[0x8e] = 1
                if failure == 'sensor':
                    bus.memory[0x66] = 0x10
                original = bus.readfrom_mem
                def read(addr, reg, size, **kwargs):
                    if (failure == 'depth' and reg == 0x1900) or (failure == 'status' and reg == 0x28):
                        return b''
                    return original(addr, reg, size, **kwargs)
                bus.trace.clear()
                with patch.object(bus, 'readfrom_mem', side_effect=read), self.assertRaises(OSError):
                    dev.read_depth()
                self.assertEqual(bus.memory[0x8e], 1)
                self.assertFalse(any(e[0] == 'w' for e in bus.trace))

    def test_reported_timing_error_is_named_and_not_suppressed(self):
        raw = bytearray(raw_buffer_size(8))
        raw[-38] = 0x10
        with self.assertRaisesRegex(OSError, r'firmware=0x0000 status=0x10 .*SOF_OUTSIDE_BLANKING.*LDD=0000000000'):
            decode_frame(8, raw)

    @unittest.skipUnless(shutil.which('cc') and sys.byteorder == 'little', 'Requires little-endian C host')
    def test_official_c_transaction_parity(self):
        with tempfile.TemporaryDirectory() as tmp:
            ref = ROOT/'tests/c_reference'
            libpath = Path(tmp)/'vl53l9.so'
            subprocess.run(['cc','-shared','-fPIC','-std=gnu99','-fshort-enums','-I'+str(ref/'vl53l9'),
                            str(ref/'vl53l9/vl53l9.c'),str(ref/'vl53l9_bridge.c'),'-lm','-o',str(libpath)], check=True)
            lib = ctypes.CDLL(str(libpath)); c_bus = Bus(); py_bus = Bus()
            callback = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_int, ctypes.c_uint,
                                       ctypes.POINTER(ctypes.c_ubyte), ctypes.c_uint)
            def io(write, reg, ptr, size):
                kw = dict(mem_addr_size=16,mem_addr_le=False)
                if write: c_bus.writeto_mem(0x29,reg,bytes(ptr[:size]),**kw)
                else: ctypes.memmove(ptr,c_bus.readfrom_mem(0x29,reg,size,**kw),size)
                return 0
            cb = callback(io); lib.reference_io(cb)
            # Python additionally checks identity, command errors and final FSM.
            def normalized(bus):
                return [e for e in bus.trace if e[0]=='w' or e[1] not in (0,0x8c,0x8d)]
            for clock in (12000000, 24000000):
                c_bus = Bus(); py_bus = Bus()
                lib.reference_clock(clock)
                self.assertEqual(lib.vl53l9_init(1),0)
                dev = VL53L9(py_bus, ext_clock_hz=clock, vdda=0, vddio=1)
                self.assertEqual(normalized(py_bus),normalized(c_bus))
                self.assertEqual(py_bus.memory[0x42c:0x430], struct.pack('<I', clock))
            for context in (0,1):
                for binning in (2,4,6,8,12,24):
                    py_bus.trace.clear(); c_bus.trace.clear()
                    for name,args in [('set_context',(context,)),('set_binning',(context,binning)),
                                      ('set_exposure',(context,13)),('set_frame_period',(250000,)),
                                      ('set_sync_mode',(2,))]:
                        self.assertEqual(getattr(lib,'vl53l9_'+name)(1,*args),0)
                        getattr(dev,name)(*args)
                    self.assertEqual(normalized(py_bus),normalized(c_bus))
                    self.assertEqual(lib.vl53l9_start(1),0); dev.start()
                    for b in (py_bus,c_bus):
                        b.memory[0x8e]=1
                        b.memory[0x1800:0x1800+13608]=bytes(i%251 for i in range(13608))
                    py_bus.trace.clear(); c_bus.trace.clear()
                    buf = (ctypes.c_ubyte*raw_buffer_size(binning))()
                    self.assertEqual(lib.vl53l9_get_frame(1,buf,len(buf)),0)
                    self.assertEqual(dev.read_raw(),(binning,bytes(buf)))
                    self.assertEqual(normalized(py_bus),normalized(c_bus))
                    self.assertEqual(lib.vl53l9_stop(1),0); dev.stop()


class IntegrationTests(unittest.TestCase):
    def test_rectangular_api_orientation_and_unknown_confidence(self):
        from types import SimpleNamespace
        from api import State
        import json
        for binning, rows, cols in ((2,42,54),(4,20,24),(6,14,18),(8,10,12),(12,6,8),(24,4,4)):
            state = State(SimpleNamespace(SENSOR_MODEL='VL53L9CX', VL53L9_BINNING=binning,
                                         RANGING_HZ=10, STALE_AFTER_MS=2000))
            state.publish({'sensor':'VL53L9CX','rows':rows,'cols':cols,'calibrated':False,
                           'distance_mm':list(range(rows*cols)), 'ranging_step':[1]*(rows*cols)})
            for rotation in (0,90,180,270):
                for h in (False,True):
                    for v in (False,True):
                        state.configure_tof(dict(rotation=rotation,flip_h=h,flip_v=v))
                        code, frame = state.route('GET','/api/frame')
                        self.assertEqual(code,200)
                        self.assertFalse(frame['confidence_available'])
                        self.assertEqual((frame['native_rows'],frame['native_cols']),(rows,cols))
                        for i in range(rows*cols):
                            y,x = divmod(i,cols); height,width = rows,cols
                            for _ in range(rotation//90):
                                y,x = x,height-1-y
                                height,width = width,height
                            if h: x = width-1-x
                            if v: y = height-1-y
                            self.assertEqual(frame['distance_mm'][y][x],i)
                            self.assertEqual(frame['zone_ids'][y][x],i)
                            self.assertIsNone(frame['target_status'][y][x])
                        config = state.route('GET','/api/config')[1]
                        self.assertEqual((config['rows'],config['cols']),(height,width))
                        self.assertEqual(config['valid_statuses'],[])
                        json.dumps(frame)
            previous = state.frame
            with self.assertRaises(ValueError): state.publish(([1],[5],[1]))
            self.assertIs(state.frame, previous)
            state.error = 'bus failed'
            self.assertEqual(state.route('GET','/api/frame')[0],503)
            self.assertEqual(state.route('GET','/api/health')[1]['sensor'],'VL53L9CX')

    def test_config_requires_actual_board_settings(self):
        import importlib.util
        import config
        spec = importlib.util.spec_from_file_location('l9_application', ROOT/'main.py')
        app = importlib.util.module_from_spec(spec); spec.loader.exec_module(app)
        with patch.object(config,'VL53L9_PROCESSING','raw'), patch.object(config,'SENSOR_MODEL','VL53L9CX'), \
             patch.object(config,'VL53L9_EXT_CLOCK_HZ',None):
            with self.assertRaisesRegex(ValueError,'VL53L9_EXT_CLOCK_HZ'): app.validate_config()
            with patch.object(config,'VL53L9_EXT_CLOCK_HZ',24000000), \
                 patch.object(config,'VL53L9_VDDA',0), patch.object(config,'VL53L9_VDDIO',1):
                app.validate_config()


class AcquisitionTests(unittest.IsolatedAsyncioTestCase):
    async def test_application_selects_l9_and_stops_on_cancellation(self):
        import asyncio
        import importlib.util
        import config
        import vl53l9
        from api import State
        spec = importlib.util.spec_from_file_location('l9_acquisition',ROOT/'main.py')
        app = importlib.util.module_from_spec(spec); spec.loader.exec_module(app)
        bus = Bus()
        def factory(*args,**kwargs):
            dev = sensor(bus)
            original_start = dev.start
            def start():
                original_start()
                bus.memory[0x1800:0x1800+720] = bytes(720)
                bus.memory[0x8e] = 1
            dev.start = start
            return dev
        async def cancel(_): raise asyncio.CancelledError()
        with patch.object(config,'VL53L9_PROCESSING','raw'), patch.object(config,'SENSOR_MODEL','VL53L9CX'), \
             patch.object(config,'VL53L9_BINNING',8), \
             patch.object(app,'open_i2c',return_value=bus), patch.object(app,'enable_sensor') as enable, \
             patch.object(vl53l9,'VL53L9',side_effect=factory), \
             patch.object(app.asyncio,'sleep',side_effect=cancel):
            state = State(config)
            with self.assertRaises(asyncio.CancelledError): await app.sample(state)
            self.assertEqual(state.sequence,1)
            self.assertEqual(state.frame['sensor'],'VL53L9CX')
            self.assertEqual(bus.memory[0x8c],2)
            enable.return_value.value.assert_called_with(0)

    async def test_manual_frames_wait_for_ack_and_target_period(self):
        import asyncio
        import importlib.util
        import config
        import vl53l9
        from api import State
        from unittest.mock import Mock
        spec = importlib.util.spec_from_file_location('paced_l9', ROOT/'main.py')
        app = importlib.util.module_from_spec(spec); spec.loader.exec_module(app)
        clock = [0]
        triggers = []
        acks = []
        pending = [None]
        dev = Mock()
        def trigger():
            self.assertIsNone(pending[0], 'A second frame was triggered before ACK')
            pending[0] = clock[0]
            triggers.append(clock[0])
        def read():
            if pending[0] is None:
                return None
            # First frame overruns 100 ms period; second completes quickly.
            duration = 150 if len(acks) == 0 else 20
            if clock[0] - pending[0] < duration:
                return None
            pending[0] = None
            acks.append(clock[0])
            return dict(sensor='VL53L9CX', rows=10, cols=12, calibrated=False,
                        distance_mm=[100]*120, ranging_step=[0]*120)
        dev.trigger_frame.side_effect = trigger
        dev.read_depth.side_effect = read
        async def sleep(seconds):
            clock[0] += round(seconds*1000)
            if len(acks) >= 3 or clock[0] > 500:
                raise asyncio.CancelledError()
        with patch.object(config, 'VL53L9_PROCESSING', 'raw'), patch.object(config, 'SENSOR_MODEL', 'VL53L9CX'), \
             patch.object(config, 'VL53L9_BINNING', 8), \
             patch.object(config, 'RANGING_HZ', 10), \
             patch.object(vl53l9, 'VL53L9', return_value=dev), \
             patch.object(app, 'ticks_ms', side_effect=lambda: clock[0]), \
             patch.object(app, 'open_i2c'), patch.object(app, 'enable_sensor'), \
             patch.object(app, 'require_sensor_address'), \
             patch.object(app.asyncio, 'sleep', side_effect=sleep), patch('builtins.print'):
            state = State(config)
            with self.assertRaises(asyncio.CancelledError):
                await app.sample(state)
        self.assertEqual(state.sequence, 3)
        self.assertEqual(dev.configure.call_args.kwargs['sync_mode'], vl53l9.SYNC_MANUAL)
        self.assertGreaterEqual(triggers[1], acks[0])
        self.assertGreaterEqual(triggers[2] - triggers[1], 100)
