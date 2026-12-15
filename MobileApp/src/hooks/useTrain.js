import { useFocusEffect } from 'expo-router';
import { useCallback, useEffect, useRef, useState } from 'react';

import {
  acceptInvite, fetchPastTalks, fetchStabilityResult, fetchVoiceResult, subscribeLiveTalk, waitForSession,
} from '../api/train';

const SESSION_TICK_MS = 1000;

export function useTrain() {
  const [phase, setPhase] = useState('waiting');
  const [invite, setInvite] = useState(null);
  const [live, setLive] = useState(null);
  const [lastResult, setLastResult] = useState(null);
  const [talks, setTalks] = useState([]);
  const [sessionElapsedMs, setSessionElapsedMs] = useState(0);
  const unsubscribeRef = useRef(null);
  const sessionIntervalRef = useRef(null);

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

  // Only listens for an invite while the Train tab is actually focused, so it
  // can't pop the invite sheet up over a different tab.
  useFocusEffect(
    useCallback(() => {
      if (phase !== 'waiting') return undefined;
      return listenForSession();
    }, [phase, listenForSession]),
  );

  useEffect(() => () => {
    unsubscribeRef.current?.();
    clearInterval(sessionIntervalRef.current);
  }, []);

  async function handleAccept() {
    const { talkNumber } = await acceptInvite();
    setPhase('live');
    if (!sessionIntervalRef.current) {
      sessionIntervalRef.current = setInterval(() => {
        setSessionElapsedMs((prev) => prev + SESSION_TICK_MS);
      }, SESSION_TICK_MS);
    }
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
  }

  async function finishTalk(talkNumber) {
    setPhase('analysing');
    const [stability, pastTalks] = await Promise.all([fetchStabilityResult(talkNumber), fetchPastTalks()]);
    setLastResult(stability);
    setTalks(pastTalks);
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
    sessionElapsedMs,
    handleAccept,
    handleDecline,
  };
}
