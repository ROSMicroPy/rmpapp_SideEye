import { act, cleanup, renderHook } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import useTofSettings from './useTofSettings.js';
const settings = { rotation: 0, flip_h: false, flip_v: false };
const ok = () => ({ ok: true, json: async () => settings });
afterEach(() => { cleanup(); vi.useRealTimers(); vi.unstubAllGlobals(); });
it('recovers settings after a failed initial fetch without reconnecting', async () => {
  vi.useFakeTimers();
  const fetch = vi.fn().mockRejectedValueOnce(new TypeError('Failed to fetch')).mockResolvedValue(ok());
  vi.stubGlobal('fetch', fetch);
  const { result } = renderHook(() => useTofSettings('http://device'));
  await act(async () => {});
  expect(result.current.error).toContain('Retrying automatically');
  await act(async () => { await vi.advanceTimersByTimeAsync(1500); });
  expect(fetch).toHaveBeenCalledTimes(2);
  expect(result.current.settings).toEqual(settings);
  expect(result.current.error).toBe('');
});
it('cancels pending settings retries on disconnect', async () => {
  vi.useFakeTimers();
  const fetch = vi.fn().mockRejectedValue(new TypeError('Failed to fetch'));
  vi.stubGlobal('fetch', fetch);
  const { rerender } = renderHook(({ url }) => useTofSettings(url), { initialProps: { url: 'http://device' } });
  await act(async () => {});
  rerender({ url: '' });
  await act(async () => { await vi.advanceTimersByTimeAsync(5000); });
  expect(fetch).toHaveBeenCalledTimes(1);
});
it('does not replay a failed settings update', async () => {
  vi.useFakeTimers();
  const fetch = vi.fn().mockResolvedValueOnce(ok()).mockRejectedValue(new TypeError('Failed to fetch'));
  vi.stubGlobal('fetch', fetch);
  const { result } = renderHook(() => useTofSettings('http://device'));
  await act(async () => {});
  await act(async () => { result.current.update({ rotation: 90 }); });
  await act(async () => { await vi.advanceTimersByTimeAsync(5000); });
  expect(fetch).toHaveBeenCalledTimes(2);
  expect(result.current.error).not.toContain('Retrying automatically');
});
