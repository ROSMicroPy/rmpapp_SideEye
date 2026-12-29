"""Run on MaixCAM with the application stopped; uses board settings in config.py."""
import sys
import time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config
from hardware import open_i2c, enable_sensor, require_sensor_address
from vl53l9 import VL53L9, SYNC_MANUAL


def main():
    from maix import app
    sensor = None
    enable = enable_sensor()
    try:
        bus = open_i2c()
        require_sensor_address(bus, config.SENSOR_ADDRESS)
        sensor = VL53L9(bus, address=config.SENSOR_ADDRESS,
                        ext_clock_hz=config.VL53L9_EXT_CLOCK_HZ,
                        vdda=config.VL53L9_VDDA, vddio=config.VL53L9_VDDIO)
        sensor.configure(binning=config.VL53L9_BINNING,
                         exposure_ms=config.VL53L9_EXPOSURE_MS,
                         period_us=round(1000000/config.RANGING_HZ),
                         sync_mode=SYNC_MANUAL)
        sensor.start()
        last = time.monotonic()
        pending = False
        period = 1 / config.RANGING_HZ
        last_trigger = last - period
        while not app.need_exit():
            if not pending and time.monotonic() - last_trigger >= period:
                sensor.trigger_frame()
                last_trigger = time.monotonic()
                pending = True
            frame = sensor.read_depth()
            if frame is not None:
                pending = False
                now = time.monotonic()
                print('Frame', frame['sequence'], '%dx%d' % (frame['cols'], frame['rows']),
                      'elapsed ms', round((now-last)*1000),
                      'uncalibrated radial mm', frame['distance_mm'][:frame['cols']])
                last = now
            elif time.monotonic() - last > 5:
                raise OSError('No VL53L9 frame for five seconds')
            time.sleep(0.005)
    finally:
        try:
            if sensor is not None and sensor.running:
                sensor.stop()
        finally:
            enable.value(0)


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        pass
