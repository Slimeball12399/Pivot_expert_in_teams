import { useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';

import { fetchSessionDetail } from '../api/sessions';

export function useSessionDetail(sessionId) {
  const [session, setSession] = useState(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(null);

  useFocusEffect(
    useCallback(() => {
      let cancelled = false;
      (async () => {
        setLoading(true);
        setLoadError(null);
        try {
          const data = await fetchSessionDetail(sessionId);
          if (!cancelled) setSession(data);
        } catch {
          if (!cancelled) setLoadError('Could not load this session. Check your connection and try again.');
        } finally {
          if (!cancelled) setLoading(false);
        }
      })();
      return () => { cancelled = true; };
    }, [sessionId]),
  );

  return { session, loading, loadError };
}
