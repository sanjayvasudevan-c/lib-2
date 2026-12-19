/**
 * Replacement for a live listener: fetches every `ms` and calls `onData` for the first result and then only when it
 * changed. A failed fetch is logged and retried on the next tick. Returns the stop function.
 */
export function poll<T>(fetcher: () => Promise<T>, onData: (value: T) => void, ms: number): () => void {
  let stopped = false;
  let busy = false;
  let last: string | undefined;
  const tick = async () => {
    if (busy || stopped) return;
    busy = true;
    try {
      const value = await fetcher();
      const sig = JSON.stringify(value);
      if (!stopped && sig !== last) {
        last = sig;
        onData(value);
      }
    } catch (err) {
      console.warn('poll failed:', (err as Error)?.message);
    } finally {
      busy = false;
    }
  };
  void tick();
  const timer = setInterval(tick, ms);
  return () => {
    stopped = true;
    clearInterval(timer);
  };
}
