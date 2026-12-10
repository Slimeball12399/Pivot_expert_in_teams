import { useEffect, useState } from 'react';

import { me } from '../api/auth';
import { acceptInvite, declineInvite, fetchInvites } from '../api/invites';
import { useAuth } from '../providers/AuthProvider';

export function useInvitations() {
  const { updateUser } = useAuth();
  const [invites, setInvites] = useState([]);
  const [currentTrainer, setCurrentTrainer] = useState(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(null);
  const [acceptingId, setAcceptingId] = useState(null);
  const [decliningId, setDecliningId] = useState(null);

  useEffect(() => {
    (async () => {
      setLoading(true);
      setLoadError(null);
      try {
        const [invitesData, meData] = await Promise.all([fetchInvites(), me()]);
        setInvites(invitesData);
        const trainer = meData.profile?.trainer;
        setCurrentTrainer(trainer ? `${trainer.first_name} ${trainer.last_name}`.trim() : null);
      } catch {
        setLoadError('Could not load invitations. Try again.');
      } finally {
        setLoading(false);
      }
    })();
  }, []);

  // Returns { ok, message }, so the screen can alert the result either way.
  async function accept(invite) {
    setAcceptingId(invite.id);
    try {
      const result = await acceptInvite(invite.id);
      setInvites((prev) => prev.filter((item) => item.id !== invite.id));
      setCurrentTrainer(result.trainerName);
      try {
        // Accept already succeeded — don't fail the whole thing over this.
        updateUser(await me());
      } catch {
        // Profile's cached trainer stays stale until next login; not worth surfacing.
      }
      return {
        ok: true,
        message: `You're now linked to ${result.trainerName}.`,
      };
    } catch {
      return {
        ok: false,
        message: 'Check your connection and try again.',
      };
    } finally {
      setAcceptingId(null);
    }
  }

  async function decline(invite) {
    setDecliningId(invite.id);
    try {
      await declineInvite(invite.id);
      setInvites((prev) => prev.filter((item) => item.id !== invite.id));
      return { ok: true };
    } catch {
      return {
        ok: false,
        message: 'Check your connection and try again.',
      };
    } finally {
      setDecliningId(null);
    }
  }

  return {
    invites,
    currentTrainer,
    loading,
    loadError,
    acceptingId,
    decliningId,
    accept,
    decline,
  };
}
