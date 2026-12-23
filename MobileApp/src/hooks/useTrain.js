import { useFocusEffect } from 'expo-router';
import { useCallback, useEffect, useRef, useState } from 'react';
import { RTCPeerConnection, RTCSessionDescription } from 'react-native-webrtc';

import {
  answerSessionJoin, fetchLiveSession, fetchSessionDetail, fetchTalkDetail, joinSession,
} from '../api/sessions';

const POLL_INTERVAL_MS = 5000;
const SESSION_TICK_MS = 1000;
const ICE_GATHERING_TIMEOUT_MS = 10000;

function waitForIceGatheringComplete(peerConnection) {
  if (peerConnection.iceGatheringState === 'complete') return Promise.resolve();
  return new Promise((resolve) => {
    const timeout = setTimeout(() => {
      peerConnection.removeEventListener('icegatheringstatechange', onChange);
      resolve();
    }, ICE_GATHERING_TIMEOUT_MS);
    function onChange() {
      if (peerConnection.iceGatheringState !== 'complete') return;
      clearTimeout(timeout);
      peerConnection.removeEventListener('icegatheringstatechange', onChange);
      resolve();
    }
    peerConnection.addEventListener('icegatheringstatechange', onChange);
  });
}

// The live measures arrive as raw floats
function round1(value) {
  return value == null ? null : Math.round(value * 10) / 10;
}

function roundInt(value) {
  return value == null ? null : Math.round(value);
}

function formatDurationLabel(durationMinutes) {
  return durationMinutes != null ? `${durationMinutes} min` : null;
}

function emptyLive(talkNumber) {
  return { talkNumber, elapsedMs: 0, swayX: 0, swayY: 0, swayHistory: [] };
}

export function useTrain() {
  const [phase, setPhase] = useState('waiting');
  const [invite, setInvite] = useState(null);
  const [live, setLive] = useState(null);
  const [lastResult, setLastResult] = useState(null);
  const [talks, setTalks] = useState([]);
  const [sessionElapsedMs, setSessionElapsedMs] = useState(0);

  const peerConnectionRef = useRef(null);
  const sessionIdRef = useRef(null);
  const currentTalkRef = useRef(null);
  const talkStartedAtRef = useRef(null);
  const lastStabilityMeasuresRef = useRef(null);
  const endedCleanlyRef = useRef(false);
  const sessionIntervalRef = useRef(null);
  const talkIntervalRef = useRef(null);

  const closeConnection = useCallback(() => {
    peerConnectionRef.current?.close();
    peerConnectionRef.current = null;
    clearInterval(sessionIntervalRef.current);
    clearInterval(talkIntervalRef.current);
    sessionIntervalRef.current = null;
    talkIntervalRef.current = null;
  }, []);

  useEffect(() => () => closeConnection(), [closeConnection]);

  const returnToWaiting = useCallback(() => {
    closeConnection();
    sessionIdRef.current = null;
    currentTalkRef.current = null;
    talkStartedAtRef.current = null;
    lastStabilityMeasuresRef.current = null;
    setInvite(null);
    setLive(null);
    setLastResult(null);
    setTalks([]);
    setSessionElapsedMs(0);
    setPhase('waiting');
  }, [closeConnection]);

  const listenForSession = useCallback(() => {
    let cancelled = false;
    const interval = setInterval(async () => {
      try {
        const session = await fetchLiveSession();
        if (cancelled || !session || session.display === 'WEB') return;
        clearInterval(interval);
        setInvite(session);
        setPhase('invited');
      } catch {
        // A network blip: just try again on the next tick.
      }
    }, POLL_INTERVAL_MS);
    return () => { cancelled = true; clearInterval(interval); };
  }, []);

  useFocusEffect(
    useCallback(() => {
      if (phase !== 'waiting') return undefined;
      return listenForSession();
    }, [phase, listenForSession]),
  );

  async function finishTalk(talkId) {
    setPhase('analysing');
    const [result, session] = await Promise.all([
      fetchTalkDetail(talkId),
      fetchSessionDetail(sessionIdRef.current),
    ]);
    setLastResult({
      talkId,
      talkNumber: result.number ?? currentTalkRef.current?.number,
      durationLabel: formatDurationLabel(result.durationMinutes),
      voice: result.speechScore,
      stability: result.stabilityScore,
      pitchRange: result.voiceMeasures.pitchRange,
      loudness: result.voiceMeasures.loudness,
      pauseRhythm: result.voiceMeasures.pauseRhythm,
      pace: result.voiceMeasures.pace,
      swayDeviationMm: result.stabilityMeasures.swayDeviationMm,
      swaySpeedMms: result.stabilityMeasures.swaySpeedMms,
      timeCentredPct: result.stabilityMeasures.timeAtCentrePct,
      maxSwayMm: result.stabilityMeasures.maxDeviationMm,
    });
    setTalks(
      session.talks
        .filter((talk) => talk.id !== talkId)
        .map((talk, index) => ({
          talkNumber: talk.number ?? index + 1,
          durationLabel: formatDurationLabel(talk.durationMinutes),
          speech: talk.speechScore,
          stability: talk.stabilityScore,
        }))
        // Newest first, under the talk that just finished.
        .reverse(),
    );
    lastStabilityMeasuresRef.current = null;
    setPhase('between');
  }

  function startTalkTicking() {
    talkStartedAtRef.current = Date.now();
    clearInterval(talkIntervalRef.current);
    talkIntervalRef.current = setInterval(() => {
      setLive((prev) => (prev ? { ...prev, elapsedMs: Date.now() - talkStartedAtRef.current } : prev));
    }, SESSION_TICK_MS);
  }

  function handleControlMessage(raw) {
    const message = JSON.parse(raw);
    switch (message.type) {
      case 'snapshot': {
        currentTalkRef.current = message.talk;
        if (message.talk) startTalkTicking();
        setPhase('live');
        break;
      }
      case 'talk': {
        currentTalkRef.current = message.talk;
        if (message.event === 'started') {
          setLive(emptyLive(message.talk.number));
          startTalkTicking();
          setPhase('live');
        } else if (message.event === 'ended') {
          clearInterval(talkIntervalRef.current);
          setPhase('analysing');
        }
        break;
      }
      case 'board_status': {
        setLive((prev) => (prev ? { ...prev, boardOnline: message.state === 'online' } : prev));
        break;
      }
      case 'stability': {
        lastStabilityMeasuresRef.current = message.measures;
        setLive((prev) => ({
          ...(prev ?? emptyLive(currentTalkRef.current?.number)),
          stabilityNow: Math.round(message.stability_score),
          swaySpeedMms: round1(message.measures?.sway_speed?.value),
          timeCentredPct: roundInt(message.measures?.time_at_centre?.value),
          swayDeviationMm: round1(message.measures?.sway_deviation?.value),
        }));
        break;
      }
      case 'talk_updated': {
        finishTalk(message.talk_id);
        break;
      }
      case 'session_ended': {
        endedCleanlyRef.current = true;
        returnToWaiting();
        break;
      }
      default:
        break;
    }
  }

  function handleBoardMessage(raw) {
    const sample = JSON.parse(raw);
    setLive((prev) => {
      if (!prev) return prev;
      const point = { t: Date.now() - (talkStartedAtRef.current ?? Date.now()), x: sample.cop_x, y: sample.cop_y };
      const swayHistory = [...(prev.swayHistory ?? []), point].slice(-40);
      return { ...prev, swayX: sample.cop_x, swayY: sample.cop_y, swayHistory };
    });
  }

  async function connect(sessionId) {
    endedCleanlyRef.current = false;
    sessionIdRef.current = sessionId;

    const offer = await joinSession(sessionId);

    const peerConnection = new RTCPeerConnection({
      iceServers: offer.iceServers,
      iceTransportPolicy: offer.iceTransportPolicy,
    });
    peerConnectionRef.current = peerConnection;

    peerConnection.addEventListener('datachannel', (event) => {
      const channel = event.channel;
      if (channel.label === 'control') {
        channel.addEventListener('message', (event2) => handleControlMessage(event2.data));
      } else if (channel.label === 'board') {
        channel.addEventListener('message', (event2) => handleBoardMessage(event2.data));
      }
    });

    peerConnection.addEventListener('connectionstatechange', () => {
      const state = peerConnection.connectionState;
      if ((state === 'disconnected' || state === 'failed') && !endedCleanlyRef.current
        && sessionIdRef.current === sessionId) {
        connect(sessionId).catch(() => returnToWaiting());
      }
    });

    await peerConnection.setRemoteDescription(new RTCSessionDescription({ type: 'offer', sdp: offer.sdp }));
    const answer = await peerConnection.createAnswer();
    await peerConnection.setLocalDescription(answer);
    await waitForIceGatheringComplete(peerConnection);

    await answerSessionJoin(sessionId, peerConnection.localDescription.sdp);

    if (!sessionIntervalRef.current) {
      sessionIntervalRef.current = setInterval(() => {
        setSessionElapsedMs((prev) => prev + SESSION_TICK_MS);
      }, SESSION_TICK_MS);
    }
  }

  async function handleAccept() {
    const sessionId = invite.id;
    try {
      await connect(sessionId);
    } catch {
      // Session ended/replaced/down: fall back to waiting, polling picks it up again.
      returnToWaiting();
    }
  }

  function handleDecline() {
    setInvite(null);
    setPhase('waiting');
  }

  return {
    phase, invite, live, lastResult, talks, sessionElapsedMs, handleAccept, handleDecline,
  };
}
