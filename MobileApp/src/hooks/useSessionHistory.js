import { useFocusEffect } from 'expo-router';
import { useCallback, useMemo, useState } from 'react';

import { fetchSessionHistory } from '../api/sessions';
import { dateBadge } from '../utils/format';

export function useSessionHistory() {
  const [sessions, setSessions] = useState([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(null);
  const [searchText, setSearchText] = useState('');
  const [filter, setFilter] = useState('all');

  useFocusEffect(
    useCallback(() => {
      let cancelled = false;
      (async () => {
        setLoading(true);
        setLoadError(null);
        try {
          const { sessions: data } = await fetchSessionHistory();
          if (!cancelled) setSessions(data);
        } catch {
          if (!cancelled) setLoadError('Could not load your sessions. Check your connection and try again.');
        } finally {
          if (!cancelled) setLoading(false);
        }
      })();
      return () => { cancelled = true; };
    }, []),
  );

  const counts = useMemo(() => ({
    all: sessions.length,
    counted: sessions.filter((session) => session.counted).length,
    notCounted: sessions.filter((session) => !session.counted).length,
  }), [sessions]);

  const filteredSessions = useMemo(() => {
    const query = searchText.trim().toLowerCase();
    return sessions.filter((session) => {
      if (filter === 'counted' && !session.counted) return false;
      if (filter === 'not_counted' && session.counted) return false;
      if (!query) return true;
      const { month, day } = dateBadge(session.date);
      const dateText = `${month} ${day}`.toLowerCase();
      return session.title.toLowerCase().includes(query) || dateText.includes(query);
    });
  }, [sessions, filter, searchText]);

  return {
    sessions: filteredSessions,
    counts,
    loading,
    loadError,
    searchText,
    setSearchText,
    filter,
    setFilter,
  };
}
