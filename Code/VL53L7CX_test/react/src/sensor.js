export const STALE_MS = 2000;

export function normalizeUrl(value) {
  const url = new URL(value.trim());
  if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password || url.search || url.hash) {
    throw new Error('Enter an HTTP or HTTPS device URL without credentials, a query, or a fragment.');
  }
  return url.href.replace(/\/+$/, '');
}

const L9_SHAPES = { 2: [42, 54], 4: [20, 24], 6: [14, 18], 8: [10, 12], 12: [6, 8], 24: [4, 4] };

export function validateFrame(frame) {
  const rows = frame?.rows, cols = frame?.cols;
  const isL9 = frame?.sensor === 'VL53L9CX';
  const native = isL9 ? L9_SHAPES[frame.binning] : [rows, cols];
  const shapeOK = isL9 ? native && ((rows === native[0] && cols === native[1]) ||
    (rows === native[1] && cols === native[0])) : frame?.sensor === 'VL53L7CX' && [4, 8].includes(rows) && cols === rows;
  const grid = (values, valid) => Array.isArray(values) && values.length === rows &&
    values.every(row => Array.isArray(row) && row.length === cols && row.every(valid));
  const nonnegative = value => Number.isInteger(value) && value >= 0;
  const statusValid = isL9 ? value => value === null : nonnegative;
  if (!shapeOK || frame.units !== 'mm' || !nonnegative(frame.sequence) || !nonnegative(frame.timestamp_ms) ||
      !nonnegative(frame.age_ms) || !grid(frame.distance_mm, v => (v === -1 || v === -2) || v === null || (nonnegative(v) && (!isL9 || v <= 32767))) ||
      !grid(frame.target_status, statusValid) || !grid(frame.targets_detected, statusValid) ||
      (isL9 && (!((frame.calibrated === false && frame.confidence_available === false && frame.distance_kind === 'raw_radial') ||
        (frame.calibrated === true && frame.confidence_available === true && frame.distance_kind === 'perpendicular' &&
          grid(frame.confidence, v => v === null || Number.isFinite(v)) &&
          grid(frame.filter_status, nonnegative) &&
          grid(frame.raw_distance_mm, v => nonnegative(v) && v <= 32767) &&
          grid(frame.reflectance, v => v === null || Number.isFinite(v)))) ||
        frame.native_rows !== native[0] || frame.native_cols !== native[1] ||
        !grid(frame.ranging_step, v => v === 0 || v === 1)))) {
    throw new Error('Unexpected sensor response. Check the device URL and firmware.');
  }
  if (isL9 && frame.calibrated && frame.distance_mm.some((r, y) => r.some((v, x) => v !== null && v >= 0 &&
      (frame.filter_status[y][x] !== 0 || frame.confidence[y][x] === null)))) throw new Error('Invalid filtered depth');
  if (frame.distance_correction !== undefined) {
    if (!isL9 || !frame.calibrated || typeof frame.distance_correction?.profile !== 'string' ||
        !grid(frame.factory_distance_mm, v => v === null || (nonnegative(v) && v <= 32767)) ||
        !grid(frame.correction_applied, v => typeof v === 'boolean') ||
        frame.distance_mm.some((row, y) => row.some((v, x) => {
          if (v === -1 || v === -2) return false;
          const original = frame.factory_distance_mm[y][x], applied = frame.correction_applied[y][x];
          return (v === null) !== (original === null) || (applied && v === null) || (!applied && v !== original);
        }))) throw new Error('Invalid distance correction maps');
  }
  if (frame.zone_ids !== undefined && (!grid(frame.zone_ids, v => nonnegative(v) && v < rows * cols) ||
      new Set(frame.zone_ids.flat()).size !== rows * cols)) throw new Error('Invalid native zone mapping');
  if (isL9 && !frame.zone_ids) throw new Error('Missing native zone mapping');
  if (frame.age_ms >= STALE_MS) throw new Error('Sensor data stale');
  return frame;
}

export function getZones(frame, rotation = 0, flip = false, strict = false) {
  const rows = frame?.rows || 8, cols = frame?.cols || 8;
  let ids = Array.from({ length: rows }, (_, y) => Array.from({ length: cols }, (_, x) => y * cols + x));
  for (let turn = 0; turn < rotation / 90; turn++) {
    ids = Array.from({ length: ids[0].length }, (_, x) => ids.map(row => row[x]).reverse());
  }
  if (flip) ids = ids.map(row => row.slice().reverse());
  return ids.flat().map(index => {
    const row = Math.floor(index / cols), col = index % cols;
    const status = frame?.target_status[row][col];
    const targets = frame?.targets_detected[row][col];
    const raw = frame?.distance_mm[row][col] ?? null;
    const id = frame?.zone_ids?.[row]?.[col] ?? index;
    const nativeCols = frame?.native_cols || cols;
    return { id, row: Math.floor(id / nativeCols), col: id % nativeCols, status, targets,
      outsideInterest: raw === -1 || raw === -2,
      step: frame?.ranging_step?.[row]?.[col],
      factoryMm: frame?.factory_distance_mm?.[row]?.[col], correctionApplied: frame?.correction_applied?.[row]?.[col],
      confidence: frame?.confidence?.[row]?.[col], filterStatus: frame?.filter_status?.[row]?.[col],
      mm: raw === -1 || raw === -2 ? null : frame?.sensor === 'VL53L9CX' ? raw :
        targets > 0 && (status === 5 || (!strict && status === 9)) ? raw : null };
  });
}

export function distanceColor(mm, maximum, minimum = 0, outsideInterest = false) {
  if (outsideInterest || mm === -1 || mm === -2) return '#d3d3d3';
  return mm === null ? '#303a40' : `hsl(${Math.min(1, Math.max(0, (mm - minimum) / (maximum - minimum))) * 240} 75% 32%)`;
}
