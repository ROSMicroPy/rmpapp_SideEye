"""Empirical static-white-target correction; input is ST perpendicular depth in mm."""
import math

PROFILE = 'sideeye-white-target-2026-11-17-v1'
CALIBRATION_SHA256 = '8fee08fb5f3d5c19a504b5483b93e3e081c7146d04ea25ae28528df9eb142204'
# Mean of approach/return central medians where both exist. Not a per-zone calibration.
KNOTS = ((158.5, 150.0), (186.0, 175.0), (212.25, 200.0),
         (239.25, 225.0), (261.75, 250.0), (284.5, 275.0), (307.25, 300.0))


PROFILE_54 = 'sideeye-54x42-white-target-2026-11-17-v1'
SLOPE_54 = 1.0545255562459985
INTERCEPT_54 = -30.346036486398194
INPUT_RANGE_54 = (228.75, 323.5)


def correct(value, binning=6):
    """Return (integer distance, applied). Preserve invalid/out-of-range values."""
    if binning not in (2, 6):
        raise ValueError('No distance correction for this binning')
    if value is None:
        return None, False
    if not math.isfinite(value):
        raise ValueError('Nonfinite factory distance')
    if binning == 2:
        if not INPUT_RANGE_54[0] <= value <= INPUT_RANGE_54[1]:
            return value, False
        return round(SLOPE_54 * value + INTERCEPT_54), True
    if not KNOTS[0][0] <= value <= KNOTS[-1][0]:
        return value, False
    for (x0, y0), (x1, y1) in zip(KNOTS, KNOTS[1:]):
        if value <= x1:
            return round(y0 + (value-x0)*(y1-y0)/(x1-x0)), True


def apply(frame):
    if frame['calibration_sha256'] != CALIBRATION_SHA256:
        raise ValueError('Distance correction profile belongs to a different factory calibration')
    if 'distance_correction' in frame or 'factory_distance_mm' in frame:
        raise ValueError('Frame already has distance correction')
    binning = frame.get('binning', 6)
    expected = {2: (42, 54), 6: (14, 18)}.get(binning)
    if expected != (frame['rows'], frame['cols']):
        raise ValueError('Correction requires matching native frame dimensions')
    original = frame['distance_mm'][:]
    mapped = [correct(value, binning) for value in original]
    frame.update(factory_distance_mm=original,
                 distance_mm=[v for v, _ in mapped],
                 correction_applied=[applied for _, applied in mapped],
                 distance_correction={'profile': PROFILE, 'method': 'piecewise-linear',
                     'input_range_mm': [KNOTS[0][0], KNOTS[-1][0]],
                     'reference_range_mm': [150, 300], 'outside_range': 'factory-unchanged',
                     'scope': 'experimental static-white-target central calibration'})
    if binning == 2:
        frame['distance_correction'] = {
            'profile': PROFILE_54, 'method': 'scale-offset', 'binning': 2,
            'slope': SLOPE_54, 'intercept_mm': INTERCEPT_54,
            'input_range_mm': list(INPUT_RANGE_54), 'reference_range_mm': [210, 310],
            'outside_range': 'factory-unchanged',
            'scope': 'experimental 54x42 static-white-target 40-zone fit; whole-field accuracy unverified'}
    return frame
