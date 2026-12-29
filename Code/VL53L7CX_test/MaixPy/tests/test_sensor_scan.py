"""Bring-up works standalone and avoids the native MaixPy register-read binding."""
import asyncio
import importlib.util
from pathlib import Path
import runpy
import sys
from types import ModuleType
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


class ScanTests(unittest.TestCase):
    def test_single_file_scan_has_no_project_dependencies_or_register_reads(self):
        maix = ModuleType('maix')
        peripheral = ModuleType('maix.peripheral')
        maix.err = Mock()
        peripheral.gpio = Mock()
        peripheral.pinmap = Mock()
        peripheral.i2c = Mock()
        bus = peripheral.i2c.I2C.return_value
        bus.scan.return_value = [0x55, 0x5d]
        modules = {'maix': maix, 'maix.peripheral': peripheral,
                   'config': None, 'hardware': None}
        with patch.dict(sys.modules, modules), patch('time.sleep'), patch('builtins.print'), \
             patch('os.open', return_value=42), patch('os.close'), \
             patch('fcntl.ioctl', side_effect=OSError(121, 'Remote I/O error')) as ioctl:
            runpy.run_path(str(ROOT/'i2cscan.py'), run_name='__main__')
        ioctl.assert_called_once()  # Probe even when the scan lists only EEPROM.
        bus.readfrom_mem.assert_not_called()
        peripheral.pinmap.set_pin_function.assert_any_call('A23', 'GPIOA23')
        self.assertEqual([c.args[0] for c in peripheral.gpio.GPIO.return_value.value.call_args_list], [1, 1])

    def test_preflight_rejects_eeprom_only_without_register_reads(self):
        from hardware import require_sensor_address
        bus = Mock()
        bus.scan.return_value = [0x55, 0x5d]
        with patch('i2cscan.probe_vl53l9', side_effect=OSError('No ACK')), \
             self.assertRaisesRegex(OSError, 'No ACK'), patch('builtins.print'):
            require_sensor_address(bus, 0x29)
        with patch('i2cscan.probe_vl53l9', return_value=0x53334c39) as probe, patch('builtins.print'):
            require_sensor_address(bus, 0x29)
        probe.assert_called_once()
        bus.readfrom_mem.assert_not_called()
        bus.scan.return_value = [0x29, 0x55, 0x5d]
        with patch('builtins.print'):
            require_sensor_address(bus, 0x29)
        bus.readfrom_mem.assert_not_called()

    def test_project_diagnostic_skips_camera_and_acquisition(self):
        import config
        import i2cscan
        spec = importlib.util.spec_from_file_location('scan_application', ROOT/'main.py')
        app = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(app)
        with patch.object(config, 'SENSOR_DIAGNOSTIC_ONLY', True), \
             patch.object(i2cscan, 'main') as scan, \
             patch.object(app, 'validate_config') as validate, \
             patch.object(app, 'sample') as sample:
            asyncio.run(app.main())
        scan.assert_called_once_with(config)
        validate.assert_not_called()
        sample.assert_not_called()

    def test_linux_probe_wire_format_and_cleanup(self):
        import ctypes
        from i2cscan import probe_vl53l9
        def transfer(fd, request, data):
            self.assertEqual((fd, request, data.nmsgs), (42, 0x0707, 2))
            write, read = data.msgs[0], data.msgs[1]
            self.assertEqual((write.addr, write.flags, write.len), (0x29, 0, 2))
            self.assertEqual(ctypes.string_at(write.buf, 2), b'\x00\x00')
            self.assertEqual((read.addr, read.flags, read.len), (0x29, 1, 4))
            ctypes.memmove(read.buf, b'\x39\x4c\x33\x53', 4)
            return 2
        with patch('os.open', return_value=42) as opened, patch('os.close') as closed, \
             patch('fcntl.ioctl', side_effect=transfer):
            self.assertEqual(probe_vl53l9(5, 0x29), 0x53334c39)
        opened.assert_called_once()
        self.assertEqual(opened.call_args.args[0], '/dev/i2c-5')
        closed.assert_called_once_with(42)
        with patch('os.open', return_value=42), patch('os.close') as closed, \
             patch('fcntl.ioctl', return_value=1), self.assertRaisesRegex(OSError, 'Incomplete'):
            probe_vl53l9(5, 0x29)
        closed.assert_called_once_with(42)
