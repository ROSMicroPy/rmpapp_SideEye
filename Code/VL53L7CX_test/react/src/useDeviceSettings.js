import { useEffect, useRef, useState } from 'react';

export default function useDeviceSettings(baseUrl, endpoint, validate) {
  const [state, setState] = useState({ settings: null, busy: false, error: '' });
  const connection = useRef(null);
  useEffect(() => {
    const session = { controller: new AbortController(), updating: false };
    connection.current = session;
    setState({ settings: null, busy: !!baseUrl, error: '' });
    if (baseUrl) request('GET', undefined, session);
    return () => { clearTimeout(session.retryTimer); session.controller.abort(); connection.current = null; };
  }, [baseUrl, endpoint, validate]);

  async function request(method, values, session) {
    const controller = new AbortController();
    const abort = () => controller.abort();
    session.controller.signal.addEventListener('abort', abort);
    const timeout = setTimeout(abort, 5000);
    let retryable = true;
    try {
      const response = await fetch(`${baseUrl}${endpoint}`, {
        method, signal: controller.signal, cache: 'no-store',
        ...(method === 'POST' ? { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(values) } : {}),
      });
      const data = await response.json();
      if (!response.ok) {
        retryable = response.status >= 500 || response.status === 408 || response.status === 429;
        throw new Error(data.error || `HTTP ${response.status}`);
      }
      retryable = false;
      const settings = validate(data);
      if (connection.current === session) setState({ settings, busy: false, error: '' });
    } catch (error) {
      if (connection.current === session) {
        const retry = method === 'GET' && retryable;
        const source = endpoint.includes('/camera/') ? 'Camera settings' : 'ToF settings';
        const reason = error.name === 'AbortError' ? 'request timed out' : error.message;
        setState(previous => ({ ...previous, busy: false,
          error: `${source}: ${reason}${retry ? '. Retrying automatically.' : ''}` }));
        // Retry reads only: replaying a failed POST could apply an uncertain mutation twice.
        if (retry) session.retryTimer = setTimeout(() => {
          if (connection.current === session) request('GET', undefined, session);
        }, 1500);
      }
    } finally {
      clearTimeout(timeout);
      session.controller.signal.removeEventListener('abort', abort);
      session.updating = false;
    }
  }
  function update(values) {
    const session = connection.current;
    if (!baseUrl || !session || session.updating || state.busy || !state.settings) return;
    session.updating = true;
    setState(previous => ({ ...previous, busy: true, error: '' }));
    request('POST', values, session);
  }
  return { ...state, update };
}
