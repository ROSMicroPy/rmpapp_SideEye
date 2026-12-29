import useDeviceSettings from './useDeviceSettings.js';

function validate(data) {
  if (![0, 90, 180, 270].includes(data?.rotation) || typeof data?.flip_h !== 'boolean' ||
      typeof data?.flip_v !== 'boolean') throw new Error('ToF controls require updated MaixPy firmware');
  for (const key of ['minRangeValidDistance', 'maxRangeValidDistance']) {
    if (data[key] !== undefined && (!Number.isInteger(data[key]) || data[key] < 0)) {
      throw new Error('Invalid ToF range settings');
    }
  }
  return data;
}
export default function useTofSettings(baseUrl) {
  return useDeviceSettings(baseUrl, '/api/tof/settings', validate);
}
