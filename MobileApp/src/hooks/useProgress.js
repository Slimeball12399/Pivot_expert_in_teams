import { useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';

import { fetchProgress } from '../api/progress';

export function useProgress() {
  const [period, setPeriod] = useState('8w');
  const [progress, setProgress] = useState(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(null);

  useFocusEffect(
    useCallback(() => {
      let cancelled = false;
      (async () => {
        setLoading(true);
        setLoadError(null);
        try {
          const data = await fetchProgress({ period });
          if (!cancelled) setProgress(data);
        } catch {
          if (!cancelled) setLoadError('Could not load your progress. Check your connection and try again.');
        } finally {
          if (!cancelled) setLoading(false);
        }
      })();
      return () => { cancelled = true; };
    }, [period]),
  );

  return { progress, loading, loadError, period, setPeriod };
}
