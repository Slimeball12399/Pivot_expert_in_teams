import { useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';

import { fetchSessionDetail } from '../api/sessions';

// How often to look again while a talk is still being analysed. 
const ANALYSIS_POLL_MS = 5000;

export function useSessionDetail(sessionId) {
  const [session, setSession] = useState(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(null);

  useFocusEffect(
    useCallback(() => {
      let cancelled = false;
      let timer = null;
      async function load(first) {
        if (first) {
          setLoading(true);
          setLoadError(null);
        }
        try {
          const data = await fetchSessionDetail(sessionId);
          if (cancelled) return;
          setSession(data);
          if (data.talks.some((talk) => talk.status === 'PROCESSING')) {
            timer = setTimeout(() => load(false), ANALYSIS_POLL_MS);
          }
        } catch {
          if (!cancelled && first) {
            setLoadError('Could not load this session. Check your connection and try again.');
          }
        } finally {
          if (!cancelled && first) setLoading(false);
        }
      }

      load(true);
      return () => {
        cancelled = true;
        if (timer) clearTimeout(timer);
      };
    }, [sessionId]),
  );

  return { session, loading, loadError };
}
