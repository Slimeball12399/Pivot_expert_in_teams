import { useEffect, useState } from 'react';

import { fetchInvites } from '../api/invites';
import { useAuth } from '../providers/AuthProvider';

export function useInitialRoute() {
  const { isAuthenticated, isLoading, user } = useAuth();
  const [checkingInvites, setCheckingInvites] = useState(false);
  const [hasPendingInvites, setHasPendingInvites] = useState(false);

  useEffect(() => {
    if (!isAuthenticated || user.role !== 'speaker') return;
    let cancelled = false;
    (async () => {
      setCheckingInvites(true);
      try {
        const invites = await fetchInvites();
        if (!cancelled) setHasPendingInvites(invites.length > 0);
      } catch {
        if (!cancelled) setHasPendingInvites(false);
      } finally {
        if (!cancelled) setCheckingInvites(false);
      }
    })();
    return () => { cancelled = true; };
  }, [isAuthenticated, user]);

  if (isLoading || checkingInvites) return { ready: false, href: null };
  if (!isAuthenticated) return { ready: true, href: '/(auth)/login' };
  if (user.role === 'admin') return { ready: true, href: '/(admin)/boards' };
  if (hasPendingInvites) return { ready: true, href: '/invitations' };
  return { ready: true, href: '/progress' };
}
