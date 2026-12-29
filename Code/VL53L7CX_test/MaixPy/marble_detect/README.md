# Red, yellow and green marble detection

The default detector now segments saturated red, yellow and green regions in HSV,
then filters their external contours by area, aspect ratio, extent, circularity
and simple polygon shape. It does not use Canny or search a range of circle radii.
Red has two hue ranges because OpenCV hue wraps at 179/0. A small closing operation
joins fragmented color regions; reflection holes are ignored by external contours.

This change was checked against a captured device frame containing all three
marbles: the replacement detected green, red and yellow while rejecting the small
background detail selected by the previous detector. This is not validation over
all lighting or scenes. Live device speed must still be measured after deployment.

Tune constants in `detector.py`:

- `COLOR_RANGES`: OpenCV HSV bounds (H 0–179, S/V 0–255). Minimum saturation 65;
  low minimum brightness allows the dark, backlit green/red marbles in the sample.
- `MIN_COLOR_AREA = 100`: rejects tiny colored noise; reduce for distant marbles.
- Radius 3–65 pixels and relaxed shape limits accommodate blurred boundaries.
- `EXPOSURE_US = None`: auto exposure. Strong backlighting still hurts visibility;
  illuminate the marbles from the camera side when possible.

This is a colored-object candidate detector, not a marble classifier. Similar
colored round background objects can trigger it. Clear, white or other colored
marbles are outside its configured scope. Touching same-color marbles may merge.
No motion is required. Maximum 64 contours per color undergo shape filtering;
maximum output is 16 candidates.

Requires OpenCV and NumPy. MaixPy RGB pixels are borrowed using the documented
[image2cv conversion](https://wiki.sipeed.com/maixpy/doc/en/vision/opencv.html);
processing does not mutate the original frame. The service owns the camera and
publishes each annotated JPEG together with matching metadata. Acquisition and
raw-video controls remain supported. No frames are recorded by the application.

The API identifies the algorithm as `hsv-color-candidates`, adds each object's
`color`, and labels candidates by color. `magnitude` remains a 0–1000 shape score,
not confidence. IDs are local to a frame. The React object heading displays the
algorithm name so deployed versions can be checked.

Timing fields show capture-call, detection, annotation and JPEG time; the viewer
also shows HTTP+JSON time (server wait plus transfer and parsing). These are not
sensor-to-screen latency. Device capture timing excludes exposure/buffer age;
base64 encoding and rendering are not included. The 10 Hz publication cap remains.
