import { useFocusEffect } from 'expo-router';
import { useCallback, useRef, useState } from 'react';

import { useAppResume } from '@/hooks/use-app-resume';
import { cachedResponse, rememberResponse } from '@/lib/api-cache';

// Loads data whenever the screen gains focus, so switching tabs always shows
// fresh state (e.g. a check-off on Dungeons is reflected on Home). Until then it shows
// the last response any screen got from the same fetcher, so a screen opens instantly.
// `fetcher` must be stable - pass a module-level function like `api.summary`.
export function useApiData<T>(fetcher: () => Promise<T>) {
  const [data, setData] = useState<T | null>(() => cachedResponse(fetcher) ?? null);
  const [error, setError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  // Bumped by mutate: a load that started before a local change would undo it, so its
  // answer is dropped (the reload after the save brings the server's version)
  const generation = useRef(0);

  const load = useCallback(
    async (showSpinner: boolean) => {
      if (showSpinner) setRefreshing(true);
      const started = generation.current;
      try {
        const value = await fetcher();
        if (started !== generation.current) return;
        rememberResponse(fetcher, value);
        setData(value);
        setError(null);
      } catch (e) {
        setError(e instanceof Error ? e.message : String(e));
      } finally {
        if (showSpinner) setRefreshing(false);
      }
    },
    [fetcher],
  );

  // Show a change before the server confirms it (optimistic). Other screens see it too.
  const mutate = useCallback(
    (update: (current: T) => T) => {
      generation.current += 1;
      setData((current) => {
        if (current === null) return current;
        const next = update(current);
        rememberResponse(fetcher, next);
        return next;
      });
    },
    [fetcher],
  );

  useFocusEffect(
    useCallback(() => {
      load(false);
    }, [load]),
  );
  // Focus doesn't change when the app returns from the background, so refresh
  // then too - otherwise reopening the app shows whatever was loaded before
  useAppResume(() => load(false));

  return {
    data,
    error,
    refreshing,
    loading: data === null && error === null,
    reload: () => load(true),
    reloadQuietly: () => load(false),
    mutate,
  };
}
