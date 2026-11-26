// The last response of each API call, shared by every screen: a screen opens with what
// another already loaded (Customize with Home's companions) and refreshes behind it.
// Keyed by the fetcher itself; a WeakMap, so one-off fetchers (a seal's page) don't pile up.
let cache = new WeakMap<object, unknown>();

export function cachedResponse<T>(fetcher: () => Promise<T>): T | undefined {
  return cache.get(fetcher) as T | undefined;
}

export function rememberResponse<T>(fetcher: () => Promise<T>, value: T) {
  cache.set(fetcher, value);
}

// On sign-in and sign-out, so nobody ever sees the previous account's data
export function clearApiCache() {
  cache = new WeakMap();
}
