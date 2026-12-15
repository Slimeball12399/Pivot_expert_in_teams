import { useCallback, useEffect, useRef, useState } from 'react';

import {
  acceptInvite, fetchStabilityResult, fetchTalksInSession, fetchVoiceResult, subscribeLiveTalk, waitForSession,
} from '../api/train';

export function useTrain() {
  const [phase, setPhase] = useState('waiting');
  const [invite, setInvite] = useState(null);
  const [live, setLive] = useState(null);
  const [lastResult, setLastResult] = useState(null);
  const [talks, setTalks] = useState([]);
  const unsubscribeRef = useRef(null);

  const listenForSession = useCallback(() => {
    let cancelled = false;
    (async () => {
      const found = await waitForSession();
      if (!cancelled) {
        setInvite(found);
        setPhase('invited');
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => listenForSession(), [listenForSession]);

  useEffect(() => () => unsubscribeRef.current?.(), []);

  async function handleAccept() {
    const { talkNumber } = await acceptInvite();
    setPhase('live');
    unsubscribeRef.current = subscribeLiveTalk({
      talkNumber,
      onTick: (tick) => {
        setLive(tick);
        if (tick.done) {
          unsubscribeRef.current?.();
          unsubscribeRef.current = null;
          finishTalk(talkNumber);
        }
      },
    });
  }

  function handleDecline() {
    setPhase('waiting');
    setInvite(null);
    listenForSession();
  }

  async function finishTalk(talkNumber) {
    setPhase('analysing');
    const [stability, talksSoFar] = await Promise.all([fetchStabilityResult(talkNumber), fetchTalksInSession()]);
    setLastResult(stability);
    setTalks(talksSoFar);
    const voice = await fetchVoiceResult(talkNumber);
    setLastResult((prev) => ({ ...prev, ...voice }));
    setPhase('between');
  }

  return {
    phase,
    invite,
    live,
    lastResult,
    talks,
    handleAccept,
    handleDecline,
  };
}
