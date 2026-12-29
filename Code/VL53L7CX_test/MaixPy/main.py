"""MaixCAM VL53L7CX/VL53L9CX sensor and asyncio REST application."""
import asyncio
from hardware import open_i2c, enable_sensor, require_sensor_address
import config
from api import HTTPServer, State, ticks_ms, ticks_diff


def validate_config():
    if config.CAMERA_PUBLISH_HZ <= 0 or not 51 <= config.CAMERA_JPEG_QUALITY <= 100:
        raise ValueError("Invalid camera publish rate or JPEG quality")
    model = getattr(config, "SENSOR_MODEL", "VL53L7CX")
    if model not in ("VL53L7CX", "VL53L9CX"):
        raise ValueError("SENSOR_MODEL must be VL53L7CX or VL53L9CX")
    if model == "VL53L7CX":
        if config.RESOLUTION not in (16, 64):
            raise ValueError("RESOLUTION must be 16 or 64")
        max_hz = 15 if config.RESOLUTION == 64 else 60
    else:
        from vl53l9 import _integer, raw_buffer_size
        _integer(config.VL53L9_EXT_CLOCK_HZ, 6000000, 27000000, "VL53L9_EXT_CLOCK_HZ")
        _integer(config.VL53L9_VDDA, 0, 1, "VL53L9_VDDA")
        _integer(config.VL53L9_VDDIO, 0, 1, "VL53L9_VDDIO")
        _integer(config.VL53L9_EXPOSURE_MS, 1, 30, "VL53L9_EXPOSURE_MS")
        raw_buffer_size(config.VL53L9_BINNING)
        max_hz = 100
    if type(config.RANGING_HZ) is not int or not 1 <= config.RANGING_HZ <= max_hz:
        raise ValueError("Invalid RANGING_HZ for sensor/resolution")
    if "\r" in config.CORS_ORIGIN or "\n" in config.CORS_ORIGIN:
        raise ValueError("Invalid CORS_ORIGIN")
    if config.STALE_AFTER_MS < 1000 // config.RANGING_HZ:
        raise ValueError("STALE_AFTER_MS is shorter than a frame period")


async def sample(state):
    sensor = None
    bus = None
    enable = None
    model = getattr(config, 'SENSOR_MODEL', 'VL53L7CX')
    recoverable_errors = ()
    try:
        if model == 'VL53L9CX':
            from vl53l9 import VL53L9, DRIVER_VERSION, SYNC_MANUAL
        else:
            from vl53l7cx import VL53L7CX, CorruptFrameError, DRIVER_VERSION
            recoverable_errors = (CorruptFrameError,)
    except ImportError as exc:
        state.error = "%s driver unavailable: %s; upload driver and sensor assets" % (model, exc)
        print(state.error)
        return
    print(model, 'driver:', DRIVER_VERSION, 'I2C requested Hz:', config.I2C_FREQUENCY)
    while True:
        try:
            processor = None
            enable = enable_sensor()
            bus = open_i2c()
            state.error = "Sensor initializing"
            print("Initializing", model, "(firmware upload may take several seconds)")
            # Initialization is synchronous; HTTP pauses during this step.
            if model == 'VL53L9CX':
                require_sensor_address(bus, config.SENSOR_ADDRESS)
                sensor = VL53L9(bus, address=config.SENSOR_ADDRESS,
                               ext_clock_hz=config.VL53L9_EXT_CLOCK_HZ,
                               vdda=config.VL53L9_VDDA, vddio=config.VL53L9_VDDIO)
                sensor.configure(binning=config.VL53L9_BINNING,
                                 exposure_ms=config.VL53L9_EXPOSURE_MS,
                                 period_us=round(1000000 / config.RANGING_HZ),
                                 sync_mode=SYNC_MANUAL)
                processing = getattr(config, 'VL53L9_PROCESSING', 'raw')
                if processing not in ('raw', 'factory'):
                    raise ValueError('VL53L9_PROCESSING must be raw or factory')
                if processing == 'factory':
                    from vl53l9_isp import Processor
                    if config.VL53L9_BINNING not in Processor.SUPPORTED_BINNINGS:
                        raise ValueError('Factory ISP supports VL53L9_BINNING=2 or 6')
                    calibration = sensor.get_calibration()  # Standby, before ranging.
                    processor = Processor(calibration, binning=config.VL53L9_BINNING,
                        temporal=getattr(config, 'VL53L9_TEMPORAL_FILTER', True),
                        cover_glass=getattr(config, 'VL53L9_COVER_GLASS', False),
                        distance_correction=getattr(config, 'VL53L9_DISTANCE_CORRECTION', False))
                    print('Temporal filter:', processor.temporal, 'Distance correction:', processor.distance_correction)
                    print('Factory calibration SHA256:', processor.calibration_sha256)
                sensor.start()
            else:
                sensor = VL53L7CX(bus, config.SENSOR_ADDRESS)
                sensor.start(config.RESOLUTION, config.RANGING_HZ)
            print('Sensor initialized; shape:', state.native_shape(), 'Hz:', config.RANGING_HZ,
                  'ready poll ms: 5')
            last = ticks_ms()
            corrupt_count = 0
            frame_pending = False
            trigger_period_ms = 1000 / config.RANGING_HZ
            last_trigger = last - trigger_period_ms
            if model == 'VL53L9CX':
                print('VL53L9 host-triggered', 'factory ISP' if processor else 'raw depth-only', 'target Hz:', config.RANGING_HZ)
            while True:
                try:
                    if model == 'VL53L9CX' and not frame_pending and ticks_diff(ticks_ms(), last_trigger) >= trigger_period_ms:
                        sensor.trigger_frame()
                        last_trigger = ticks_ms()
                        frame_pending = True
                    if model == 'VL53L9CX' and processor is not None:
                        raw = sensor.read_raw()
                        result = None if raw is None else processor.process(*raw)
                    else:
                        result = sensor.read_depth() if model == 'VL53L9CX' else sensor.read()
                except recoverable_errors as exc:
                    # Wait for a subsequent acquisition before reinitializing.
                    # Never publish the rejected frame or label cached data live.
                    state.error = str(exc)
                    corrupt_count += 1
                    if corrupt_count == 1:
                        print('Discarded frame:', exc)
                    result = None
                if result is not None:
                    frame_pending = False  # The read has completed the frame ACK.
                    state.publish(result)
                    last = ticks_ms()
                    if corrupt_count:
                        print('Sensor recovered; discarded reads:', corrupt_count)
                        corrupt_count = 0
                elif ticks_diff(ticks_ms(), last) > config.STALE_AFTER_MS:
                    raise OSError('Sensor stopped delivering valid frames; discarded reads=%d; last error=%s' %
                                  (corrupt_count, state.error))
                # Match the successful standalone diagnostic. Readiness polling
                # is independent of acquisition frequency: a slower check can
                # leave an available frame waiting longer under HTTP load.
                # Yield to the REST server between checks; never busy-wait.
                await asyncio.sleep(0.005)
        except Exception as exc:
            state.error = str(exc)
            print("Sensor:", exc)
        finally:
            if processor is not None:
                processor.close()
                processor = None
            if sensor is not None:
                try:
                    sensor.stop()
                except Exception:
                    pass
                sensor = None
            bus = None
            if enable is not None:
                enable.value(0)
                enable = None
        await asyncio.sleep(config.SENSOR_RETRY_MS / 1000)


async def main():
    if getattr(config, "SENSOR_DIAGNOSTIC_ONLY", False):
        from i2cscan import main as scan_sensor
        scan_sensor(config)
        return
    validate_config()
    from maix import app
    from marble_detect.service import CameraService
    camera = CameraService(config)
    state = State(config, camera)
    http = HTTPServer(state)
    server = await asyncio.start_server(http.handle, config.HTTP_HOST, config.HTTP_PORT, backlog=4)
    print("REST API listening on %s:%d; viewer URL: http://<device-ip>:%d" %
          (config.HTTP_HOST, config.HTTP_PORT, config.HTTP_PORT))
    camera.start()
    tasks = [asyncio.create_task(sample(state))]
    try:
        while not app.need_exit():
            await asyncio.sleep(0.1)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        server.close()
        await server.wait_closed()
        camera.stop()


if __name__ == '__main__':
    try:
        from telemetry import configure
        telemetry_provider = configure(config)
        try:
            asyncio.run(main())
        finally:
            telemetry_provider.shutdown()
    except KeyboardInterrupt:
        pass
