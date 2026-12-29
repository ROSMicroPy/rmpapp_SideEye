"""MaixCAM defaults. Networking is configured in the device Settings app."""
# Temporary bring-up mode: Run Project performs only an I2C scan, without camera or firmware.
# Set False after the sensor responds at 0x29 to resume REST acquisition.
SENSOR_DIAGNOSTIC_ONLY = False
I2C_ID = 5
I2C_SCL = "A15"
I2C_SDA = "A27"
I2C_FREQUENCY = 400_000  # Requested rate; I2C5 timing is controlled by the OS driver.
SENSOR_ENABLE_PIN = "A23"  # Active-high enable / LPn
# Select the attached sensor, then restart the application.
SENSOR_MODEL = "VL53L9CX"  # "VL53L7CX" or "VL53L9CX"
# STEVAL-VL53L9 / PCB4600 rev A, standard onboard oscillator configuration.
# ST schematic sheet 5: Y1 = 12 MHz, AVDD = 2.8 V, IOVDD = 1.8 V.
VL53L9_EXT_CLOCK_HZ = 12_000_000
VL53L9_VDDA = 0  # Sensor analog supply: 2.8 V
VL53L9_VDDIO = 1  # Sensor I/O supply: 1.8 V (not host-side jumper voltage)
VL53L9_BINNING = 6  # 2:54x42, 4:24x20, 6:18x14, 8:12x10, 12:8x6, 24:4x4
VL53L9_EXPOSURE_MS = 5
VL53L9_PROCESSING = "factory"  # "factory" (native ST ISP) or "raw" (diagnostic depth-only)
VL53L9_TEMPORAL_FILTER = False  # Calibration test: compare without ST temporal history
VL53L9_DISTANCE_CORRECTION = False  # Marble tests: white-target profile overcorrects marble returns
VL53L9_COVER_GLASS = False  # Set True only if glass is fitted over the ToF apertures
SENSOR_ADDRESS = 0x29  # VL53L9 7-bit address; 0x55/0x5d belong to the board EEPROM
RESOLUTION = 64  # 64 = 8x8, 16 = 4x4
RANGING_HZ = 10 # Static 54x42 full-frame test over I2C; actual rate may be lower.
HTTP_HOST = "0.0.0.0"
HTTP_PORT = 80
CORS_ORIGIN = "*"
STALE_AFTER_MS = 5000
SENSOR_RETRY_MS = 5000

# Camera detection is independent of the distance sensor.
CAMERA_ENABLED = True
CAMERA_PUBLISH_HZ = 10
CAMERA_JPEG_QUALITY = 80
CAMERA_STALE_AFTER_MS = 2000
CAMERA_RETRY_SECONDS = 5
# Physical mounting, viewed from in front of the camera looking at its lens.
SENSOR_POSITION = "above"  # Viewed in the current upright camera image.
# Nominal GC4653 stock lens; 16:9 capture preserves the native aspect ratio.
CAMERA_HFOV_DEG = 81.0
CAMERA_VFOV_DEG = 51.0
TOF_HFOV_DEG = 55.0 if SENSOR_MODEL == "VL53L9CX" else 60.0
TOF_VFOV_DEG = 42.0 if SENSOR_MODEL == "VL53L9CX" else 60.0
# Camera image coordinates: +x right, +y down. ToF face flush with lens front.
SENSOR_OFFSET_X_MM = 0.0
SENSOR_OFFSET_Y_MM = -35.0
# Empirical display adjustment, separate from physical parallax. Fraction of the
# comparison viewport height; negative moves video upward. 0.6 / 18 rows = 3.33%.
# Measured after assembly tilt correction; fixed in display axes, not sensor axes.
CAMERA_OVERLAY_SHIFT_Y = -0.6 / 18 if SENSOR_MODEL == "VL53L9CX" else 0.0

# Applied clockwise first, then flips along the displayed horizontal/vertical axes.
TOF_ROTATION = 270 if SENSOR_MODEL == "VL53L9CX" else 0
# L9 horizontal steps and raised-marble removal confirm a 90-degree CCW
# correction relative to the prior display with both flips enabled (2026-11-16).
TOF_FLIP_H = True
TOF_FLIP_V = True

# Interest range in mm; zero disables the corresponding bound.
minRangeValidDistance = 0
maxRangeValidDistance = 0
# Persistent device storage, independent of the uploaded application directory.
TOF_SETTINGS_PATH = "~/sideeye-tof-settings.json"

# OTLP protobuf over HTTP (standard collector port).
OTEL_SERVICE_NAME = "sideeye-maixpy"
OTEL_EXPORTER_OTLP_TRACES_ENDPOINT = "http://192.168.8.100:4318/v1/traces"
