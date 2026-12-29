/*
 * Native bridge to ST's VL53L9 transform library (vendor/vl53l9-transform-c).
 * One pipeline turns a raw frame into per-zone X, Y, Z (mm) + confidence, a filter
 * status and a reflectance estimate, using the connected sensor's own calibration.
 *
 * Adapted from VL53L9-UNO-Q-LiDAR dashboard/transform_bridge.c (MIT, Remi De Coster).
 * The ST library itself is under SLA0111 (see the LICENSE.txt files under vendor/).
 */
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <stdio.h>
#include "media.h"
#include "vl53l9_transform.h"
#include "vl53l9_calib_utils.h"

#define EXPORT(name) __attribute__((visibility("default")))
#define CALIB_SIZE 2332u

_Static_assert(sizeof(vl53l9_metadata_t) == 100, "ST metadata ABI mismatch");
_Static_assert(offsetof(vl53l9_metadata_t, frame_width) == 52, "ST metadata layout mismatch");

typedef struct
{
  transform_t *transform;
  unsigned width, height, zones, raw_size, binning;
  unsigned char calibration[CALIB_SIZE];
} bridge_t;

EXPORT(l9_alloc) void *l9_alloc(unsigned size) { return malloc(size); }
EXPORT(l9_free) void l9_free(void *p) { free(p); }

/* Supported uncropped firmware layouts only. No padded/cropped modes here. */
static int set_shape(bridge_t *b, unsigned binning)
{
  if (binning == 2) { b->width = 54; b->height = 42; }
  else if (binning == 6) { b->width = 18; b->height = 14; }
  else return -1;
  b->binning = binning;
  b->zones = b->width * b->height;
  b->raw_size = b->zones * 6 + b->zones / 2 + 100;
  return 0;
}

/* Check dimensions and DSS indices before ST allocates or indexes frame data. */
EXPORT(l9_validate_frame) int l9_validate_frame(const unsigned char *raw, unsigned length)
{
  bridge_t shape = {0};
  if (!raw || set_shape(&shape, length == 14842 ? 2 : length == 1738 ? 6 : 0)) return -1;
  vl53l9_metadata_t meta;
  memcpy(&meta, raw + length - sizeof(meta), sizeof(meta));
  if (meta.frame_width != shape.width || meta.frame_height != shape.height || meta.crop_enable ||
      meta.binning != shape.binning || meta.format != 1 || (meta.nb_step != 6 && meta.nb_step != 7)) return -2;
  if (meta.error_code || meta.error_status) return -4;
  for (unsigned i = 0; i < 5; i++) if (meta.reserved_ldd_error[i]) return -4;
  for (unsigned i = shape.zones * 6; i < length - sizeof(meta); i++)
  {
    if ((raw[i] & 7) >= DSS_COEFFS_NB || ((raw[i] >> 4) & 7) >= DSS_COEFFS_NB) return -3;
  }
  return 0;
}

static int caps(transform_t *t, const char *name, const char *format, unsigned w, unsigned h)
{
  property_t props[3] = {
    {"format", {.val.v_string = format, .tid = VTID_STRING}},
    {"width", {.val.v_uint32 = w, .tid = VTID_UINT32}},
    {"height", {.val.v_uint32 = h, .tid = VTID_UINT32}},
  };
  properties_t *p = properties_new(3);
  if (!p) return -1;
  for (unsigned i = 0; i < 3; i++) properties_add(p, &props[i]);
  capabilities_t *c = capabilities_new_simple(&p);
  int result = c ? transform_set_stream_capabilities(t, name, c) : -1;
  properties_free(p, NULL);
  if (c) capabilities_free(c, NULL);
  return result;
}

EXPORT(l9_destroy) void l9_destroy(void *handle)
{
  bridge_t *b = handle;
  if (!b) return;
  if (b->transform)
  {
    transform_finalize(b->transform);
    transform_release(b->transform);
    vl53l9_transform_destroy(b->transform);
  }
  free(b);
}

/* Initialization is serialized by the acquisition loop. Copy this message before retry. */
static char init_error[256];
EXPORT(l9_last_error) const char *l9_last_error(void) { return init_error; }
#define CHECK_INIT(label, expr) do { int rc = (expr); if (rc) { \
  snprintf(init_error, sizeof(init_error), "%s failed (code %d)", label, rc); goto fail; \
} } while (0)

/* temporal: 1 enables ST's temporal noise reduction (frames must be consecutive). */
EXPORT(l9_create_v2) void *l9_create_v2(const unsigned char *calibration, unsigned length, int temporal, int cover_glass, unsigned binning)
{
  snprintf(init_error, sizeof(init_error), "invalid calibration buffer length %u", length);
  if (!calibration || length != CALIB_SIZE) return NULL;
  bridge_t *b = calloc(1, sizeof(*b));
  if (!b) { snprintf(init_error, sizeof(init_error), "bridge allocation failed"); return NULL; }
  if (set_shape(b, binning)) { snprintf(init_error, sizeof(init_error), "unsupported binning %u (use 2 or 6)", binning); goto fail; }
  memcpy(b->calibration, calibration, length);
  vl53l9_calib_data_t cal = {0};
  vl53l9_calib_utils_parse_data(b->calibration, &cal);
  /* ST 1.5.0 parses rad2perp_fov_gain but does not consume it. Zero is
   * observed on hardware and must not reject otherwise usable calibration.
   * Leave the supplied bytes untouched; ST computes geometry from its defaults
   * and the factory residual offsets in _compute_calibration_maps(). */
  if (!cal.amplitude_distance || !cal.amplitude_exposure || !cal.amplitude_reflectance) {
    snprintf(init_error, sizeof(init_error), "calibration fields invalid: fov_gain=%g amp_distance=%u amp_exposure=%u amp_reflectance=%u",
      (double)cal.rad2perp_fov_gain, (unsigned)cal.amplitude_distance,
      (unsigned)cal.amplitude_exposure, (unsigned)cal.amplitude_reflectance);
    goto fail;
  }
  for (unsigned i = 0; i < DSS_COEFFS_NB; i++)
    if (!(cal.dss_short_effective_spad[i] > 0) || !(cal.dss_long_effective_spad[i] > 0)) {
      snprintf(init_error, sizeof(init_error), "calibration DSS[%u] invalid: short=%g long=%g", i,
        (double)cal.dss_short_effective_spad[i], (double)cal.dss_long_effective_spad[i]);
      goto fail;
    }
  b->transform = vl53l9_transform_create();
  if (!b->transform) { snprintf(init_error, sizeof(init_error), "ST transform allocation failed"); goto fail; }
  CHECK_INIT("initialize", transform_initialize(b->transform));
  CHECK_INIT("raw capabilities", caps(b->transform, "raw", "3DMD", b->raw_size, 1));
  CHECK_INIT("depth capabilities", caps(b->transform, "depth", "ZAPC", b->width, b->height));
  CHECK_INIT("status capabilities", caps(b->transform, "status", "CU32", b->width, b->height));
  CHECK_INIT("reflectance capabilities", caps(b->transform, "reflectance", "RF32", b->width, b->height));
  CHECK_INIT("calib-buffer", transform_set_control(b->transform, "calib-buffer", ((value_t){.val.v_ptr = b->calibration, .tid = VTID_POINTER})));
  CHECK_INIT("cover-glass", transform_set_control(b->transform, "cover-glass", ((value_t){.val.v_bool = !!cover_glass, .tid = VTID_BOOL})));
  CHECK_INIT("temporal filter", transform_set_control(b->transform, "bypass-tnr-algo", ((value_t){.val.v_bool = !temporal, .tid = VTID_BOOL})));
  CHECK_INIT("prepare", transform_prepare(b->transform));
  init_error[0] = '\0';
  return b;
fail:
  l9_destroy(b);
  return NULL;
}

/* Preserve the original entry point for older Python wrappers (18x14 only). */
EXPORT(l9_create) void *l9_create(const unsigned char *calibration, unsigned length, int temporal, int cover_glass)
{
  return l9_create_v2(calibration, length, temporal, cover_glass, 6);
}

/* xyzc: zones x {x, y, z, confidence} float (mm); status: ZONES uint32 (0 = valid);
 * reflectance: ZONES float. Returns 0 on success. */
EXPORT(l9_process) int l9_process(void *handle, const unsigned char *raw, unsigned length,
                                  float *xyzc, unsigned *status, float *reflectance)
{
  bridge_t *b = handle;
  if (!b || !raw || length != b->raw_size || !xyzc || !status || !reflectance) return -1;
  int validation = l9_validate_frame(raw, length);
  if (validation) return validation;
  memory_t m[4] = {
    {.data = (unsigned char *)raw, .size = b->raw_size, .maxsize = b->raw_size},
    {.data = (unsigned char *)xyzc, .size = b->zones * 16, .maxsize = b->zones * 16},
    {.data = (unsigned char *)status, .size = b->zones * 4, .maxsize = b->zones * 4},
    {.data = (unsigned char *)reflectance, .size = b->zones * 4, .maxsize = b->zones * 4},
  };
  memories_t mm[4];
  stream_buffer_t sb[4];
  const char *names[] = {"raw", "depth", "status", "reflectance"};
  for (unsigned i = 0; i < 4; i++)
  {
    mm[i] = (memories_t){.items = &m[i], .size = 1, .capacity = 1, .item_size = sizeof(memory_t)};
    sb[i] = (stream_buffer_t){.name = names[i], .buffer = {.memories = &mm[i]}};
  }
  stream_buffers_t streams = {.items = sb, .size = 4, .capacity = 4, .item_size = sizeof(stream_buffer_t)};
  return transform_process_stream(b->transform, &streams);
}
