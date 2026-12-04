# VL53L7CX depth monitor

React app for the MaixCAM REST service in `../MaixPy`. Displays the annotated camera image and object details on the left, and the actual
8×8 (or 4×4) sensor grid on the right, with selectable zones, distance statistics, confidence
filtering, and mounting-orientation controls. There is no simulated-data fallback.

## Run

Use Node.js 20.19+ or 22.12+ (Vite requirement: https://vite.dev/guide/).

```sh
cd react
npm install
npm run dev
```

Open the local URL printed by Vite, normally `http://localhost:5173`. Enter the
MaixCAM URL (use its IP from Settings or MaixVision), such as `http://192.168.1.50`, then click
**Connect sensor**. Enter the base URL, without `/api/frame`. The last address is
remembered locally; connecting is explicit. Disconnect before editing the URL.

The computer and MaixCAM must be reachable on the same LAN. Run the frontend over
HTTP when connecting directly to the HTTP board. For HTTPS hosting, put the
board behind an HTTPS reverse proxy. In `MaixPy/config.py`, `CORS_ORIGIN`
must be `*` or the exact frontend origin. If your browser requests local-network
access, allow it for this app.

## Reading the display

- Red is near, blue is far, gray means no valid target (or no current frame).
  The default color scale is 0–4,000 mm. Changing it only changes colors;
  readings beyond the selected scale remain visible and use the far color.
- Status 5 and status 9 with a detected target are accepted. Status 9 cells
  have a dot to mark lower confidence; the checkbox can hide these readings.
- Select any cell to inspect native zone number, row, column, raw status, and
  detected target count. Indices start at zero. Statistics use visible valid zones.
- The device applies its configured clockwise rotation first, then horizontal
  and vertical flips in display coordinates. Check mounting
  and optical orientation with an object in a known corner.
- Frame age is the device-reported age **at response**, not a UTC timestamp.
  Sequence numbers can repeat between polls and reset when the board restarts.

Requests to `GET /api/frame` run sequentially, 100 ms after each successful
response. Failures clear the grid and retry after one second. Each request has a
four-second timeout. Readings also expire after two seconds based on reported
age or a frozen sequence, including while a later request is still pending.
Disconnecting or unmounting aborts the request and clears timers. The app
validates the documented response shape before displaying it.

Sensor resolution and ranging frequency are configured on the board, not by the
frontend. Refer to `../MaixPy/README.md` and
`../MaixPy/examples/DistanceGrid.jsx` for the source REST and display contract.

## Build and test

```sh
npm test
npm run build
npm run preview
```

Deploy the generated `dist/` directory to a static web server. The frontend calls
the supplied device URL directly; it needs no application backend. Tests cover
frame validation, filtering, orientation, sequential polling, error recovery,
stale data expiry, and cancellation. Physical sensor validation requires the board.

## Paired camera comparison

`/api/camera` supplies an atomic JPEG/base64 and detection snapshot. The viewer
polls it independently of `/api/frame`, with timeout, cancellation, stale/frozen
sequence detection and retry behavior for each stream. Camera failure clears its
image and detections while ToF continues. Green numbered boxes are encoded in the
JPEG; object details use full-image pixels. Candidates are circles, not confirmed
marble classifications. All detections are listed, including outside the displayed
comparison crop. No frames are recorded by the viewer.

Both viewports are equal squares, including on narrow screens. The stock camera
image is projected into the nominal ToF viewport using API field-of-view values.
Set **Comparison distance** to the target's approximate axial depth to correct
parallax. The current VL53L9 sits 35 mm above the lens, horizontally centered,
with its face flush with the lens front. The viewer uses both API offset axes
and notes when a device still reports the previous mounting geometry.
Adjust ToF rotation/mirroring to match physical orientation. Geometry comes from
the camera API and can be tuned in the MaixPy configuration.

This is an approximate pinhole comparison using stock lens specifications, not
calibrated registration or synchronized capture. Objects at another depth have
residual parallax; ToF zones are much coarser than camera pixels. See the MaixPy
README for assumptions, geometry, and the full camera REST contract.

## Viewing modes

Use **Viewing mode** before connecting or while connected:

- **Video + distance**: both streams, with the existing equal-sized comparison panels.
- **Video only**: full, uncropped camera image and object details; no ToF polling.
- **Distance only**: distance map and controls; no camera polling or image transfers.

Changing mode aborts the hidden stream's request and clears its polling/expiry
timers. Connection status reflects only selected streams. Selecting a stream again
starts fresh polling. These are viewer modes: acquisition and contour detection
continue on the device, and the 10 Hz camera publication limit is unchanged.

**Video acquisition** and **Video object detection** are separate device controls.
They load on connection and require the updated MaixPy service. Disabling video
also disables detection; re-enabling video starts in raw-image mode. Enable object
detection explicitly to restore boxes. Requests are confirmed by the device before
the selectors update. Controls are unavailable while disconnected or applying a
change; errors are shown without claiming success. These device-wide settings
apply to every viewer, unlike the local Viewing mode selector. Reconnect to reload
settings changed by another client. Neither control changes the publication FPS cap.


ToF **Clockwise rotation**, **Mirror horizontally**, and **Mirror vertically**
now control device settings through `/api/tof/settings`. Both flips can be active.
Deploy the updated MaixPy service to use these controls. They are disabled until
the device settings are loaded and while a change is being applied. The API
returns already-oriented matrices, so React does not rotate them again. Native
zone IDs remain available in the inspector. Changes last until device restart;
edit `TOF_ROTATION`, `TOF_FLIP_H`, and `TOF_FLIP_V` in MaixPy/config.py for startup
defaults. Camera orientation is unaffected.


Detection now uses OpenCV contour candidates and auto exposure by default. Deploy
`marble_detect/detector.py` and `service.py` together with the updated viewer.
See the detector README for dependencies and tuning. Camera timing readouts show
capture-call, detection, JPEG, and browser HTTP+JSON costs; these are not an
end-to-end latency measurement. The `magnitude` field is a shape score (0–1000)
when `detector` is `contour-candidates`, not an edge-strength measurement.


The current detector is `hsv-color-candidates`: red, yellow and green color
segmentation with shape filtering. It replaces edge-based contour detection.
Object labels include color and the viewer displays the detector name. See
`MaixPy/marble_detect/README.md` for current limits and tuning. Other marble colors
require additional HSV ranges. Existing timing and acquisition controls remain.

## VL53L7CX and VL53L9CX

The viewer detects the sensor from `/api/frame`; no browser-side hardware switch
is needed. Select `SENSOR_MODEL` in the MaixPy `config.py` and restart the device.
VL53L7CX retains its 4×4/8×8 validity filtering. VL53L9CX supports 54×42, 24×20,
18×14, 12×10, 8×6 and 4×4, including transposed dimensions after device rotation.
Native zone IDs remain stable across rotations and flips.

VL53L9 factory frames contain calibrated perpendicular depth, ST confidence and
filter flags; rejected zones remain empty. Explicit raw mode is labeled as
uncalibrated radial distance. The VL53L7-only confidence filter is disabled for
either VL53L9 mode. Missing target counts are not inferred. Large grids hide inline numbers;
select a zone to inspect its distance. Both sensor types retain stale/error
handling. The device's VL53L9 electrical setup and frame contract are documented
in [the driver guide](../MaixPy/VL53L9.md).

## Persistent distance interest range

`GET /api/tof/settings` returns `minRangeValidDistance` and
`maxRangeValidDistance` in integer millimeters alongside orientation controls.
`POST /api/tof/settings` accepts either or both bounds, for example
`{"minRangeValidDistance":100,"maxRangeValidDistance":300}`. Zero disables
that bound. Enabled bounds must satisfy min < max; endpoints are inclusive.
Negative, fractional, boolean, and reversed/equal enabled bounds return HTTP 400.

Range changes are saved atomically to `/root/sideeye-tof-settings.json` on the
MaixCAM (configurable with `TOF_SETTINGS_PATH`) and loaded on application startup,
including after reboot. A failed save returns HTTP 500 without changing active
settings. Orientation retains its existing in-memory behavior.

`/api/frame` includes both active bounds. In its `distance_mm` grid, `-1` means
below the minimum and `-2` means above the maximum. `null` still means no valid
sensor reading. The compact markers preserve grid positions without transmitting
the excluded distance in that grid. Diagnostic raw/factory distance maps remain
unchanged. Filtering applies after calibration/correction and orientation; the
measurement cache is untouched, so disabling a bound restores available readings.

The React viewer reads settings when connecting, saves both bounds with **Save
distance range**, excludes markers from statistics, and displays them in light
grey. Valid readings span the full color spectrum between the bounds (200 mm is
the midpoint for 100–300 mm). A disabled minimum uses 0 for color scaling; a
disabled maximum uses max(3000, minimum + 3000) mm. This display fallback does
not reject farther readings. Deploy firmware and viewer together.
