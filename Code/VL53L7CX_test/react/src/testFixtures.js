export function cameraFrame(overrides = {}) {
  return { sequence: 1, timestamp_ms: 100, age_ms: 0, width: 320, height: 180,
    image_mime: 'image/jpeg', image_base64: '/9j/2Q==',
    geometry: { camera_hfov_deg: 81, camera_vfov_deg: 51, tof_hfov_deg: 60, tof_vfov_deg: 60, sensor_offset_x_mm: -25 },
    objects: [{ id: 0, label: 'marble candidate', bbox: { x: 50, y: 40, width: 20, height: 20 }, radius_px: 7, magnitude: 2500 }],
    ...overrides };
}

export function l9Frame(binning = 2, rotated = false) {
  const [native_rows, native_cols] = { 2: [42, 54], 4: [20, 24], 6: [14, 18], 8: [10, 12], 12: [6, 8], 24: [4, 4] }[binning];
  const [rows, cols] = rotated ? [native_cols, native_rows] : [native_rows, native_cols];
  const grid = fn => Array.from({length: rows}, (_, y) => Array.from({length: cols}, (_, x) => fn(y, x)));
  const id = (y, x) => rotated ? (native_rows - 1 - x) * native_cols + y : y * cols + x;
  return { sensor: 'VL53L9CX', binning, rows, cols, native_rows, native_cols,
    sequence: 1, timestamp_ms: 100, age_ms: 0, units: 'mm', calibrated: false,
    confidence_available: false, distance_kind: 'raw_radial',
    distance_mm: grid((y,x) => id(y,x) + 100), zone_ids: grid(id),
    target_status: grid(() => null), targets_detected: grid(() => null), ranging_step: grid(() => 1) };
}
