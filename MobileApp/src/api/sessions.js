import { apiRequest } from './client';

const PAST_STATUSES = ['FINISHED', 'CANCELLED', 'ABORTED', 'DELETED'];

function buildQuery({ limit, offset }) {
  const params = PAST_STATUSES.map((status) => `status=${status}`);
  params.push(`limit=${limit}`, `offset=${offset}`);
  return params.join('&');
}

function averageVoiceScore(talks) {
  const scores = talks.map((talk) => talk.voice_score).filter((score) => score != null);
  if (!scores.length) return null;
  return Math.round(scores.reduce((sum, score) => sum + score, 0) / scores.length);
}

function minutesBetween(startIso, endIso) {
  if (!startIso || !endIso) return null;
  return Math.round((new Date(endIso) - new Date(startIso)) / 60000);
}

function parseDurationMinutes(duration) {
  if (!duration) return null;
  const match = duration.match(/(?:(\d+) )?(\d+):(\d+):(\d+)/);
  if (!match) return null;
  const [, days, hours, minutes, seconds] = match.slice(1).map(Number);
  return Math.round(((days || 0) * 24 * 60) + (hours * 60) + minutes + (seconds / 60));
}

const NOT_COUNTED_REASON = {
  CANCELLED: 'cancelled',
  ABORTED: 'ended early',
  DELETED: 'removed',
};

function mapSession(session, talks) {
  const trainerName = session.trainer ? session.trainer.first_name : null;
  return {
    id: session.id,
    status: session.status,
    counted: session.status === 'FINISHED',
    reason: NOT_COUNTED_REASON[session.status] ?? null,
    title: trainerName ? `Training with ${trainerName}` : 'Solo practice',
    date: session.started_at ?? session.scheduled_at,
    durationMinutes: minutesBetween(session.started_at, session.ended_at),
    talkCount: talks.length,
    speechScore: averageVoiceScore(talks),
  };
}

export async function fetchSessionHistory({ limit = 20, offset = 0 } = {}) {
  const sessions = await apiRequest(`/sessions/?${buildQuery({ limit, offset })}`);
  const details = await Promise.all(
    sessions.map((session) => apiRequest(`/sessions/${session.id}/`)),
  );
  return {
    sessions: sessions.map((session, index) => mapSession(session, details[index].talks)),
    hasMore: sessions.length === limit,
  };
}

function mapVoiceMeasures(result) {
  if (!result) return null;
  return {
    pitchRangeHz: result.f0_range_q90_q10 != null ? Math.round(result.f0_range_q90_q10) : null,
    speakingRate: result.mean_speaking_rate != null ? Math.round(result.mean_speaking_rate * 10) / 10 : null,
    pauseFrequency: result.pause_frequency != null ? Math.round(result.pause_frequency) : null,
    loudnessDbfs: result.spl_dbfs != null ? Math.round(result.spl_dbfs) : null,
  };
}

function mapTalk(talk) {
  return {
    id: talk.id,
    status: talk.status,
    startedAt: talk.started_at,
    durationMinutes: parseDurationMinutes(talk.duration),
    speechScore: talk.voice_score != null ? Math.round(talk.voice_score) : null,
    stabilityScore: talk.stability_score != null ? Math.round(talk.stability_score) : null,
    voiceMeasures: mapVoiceMeasures(talk.full_voice_result),
  };
}

export async function fetchSessionDetail(sessionId) {
  const session = await apiRequest(`/sessions/${sessionId}/`);
  const talkDetails = await Promise.all(
    session.talks.map((talk) => apiRequest(`/talks/${talk.id}/`)),
  );
  return {
    ...mapSession(session, session.talks),
    talks: talkDetails.map(mapTalk),
  };
}

export async function fetchTalkDetail(talkId) {
  const talk = await apiRequest(`/talks/${talkId}/`);
  return mapTalk(talk);
}

// The talk's voice score over time 
export async function fetchTalkVoiceTimeline(talkId) {
  const talk = await apiRequest(`/talks/${talkId}/`);
  const startedAt = new Date(talk.started_at).getTime();
  return talk.partial_voice_results.map((window) => ({
    t: Math.round((new Date(window.start_at).getTime() - startedAt) / 1000),
    voiceScore: window.voice_score != null ? Math.round(window.voice_score) : null,
  }));
}

// The live session for the current speaker
export async function fetchLiveSession() {
  const sessions = await apiRequest('/sessions/?status=LIVE');
  const session = sessions[0];
  if (!session) return null;
  return {
    id: session.id,
    display: session.display,
    trainerName: session.trainer?.first_name ?? null,
    trainerLastName: session.trainer?.last_name ?? null,
    startedAt: session.started_at,
  };
}

// Joins the session's live feedback
export async function joinSession(sessionId) {
  const offer = await apiRequest(`/sessions/${sessionId}/join/`, { method: 'POST' });
  return {
    sdp: offer.sdp,
    iceServers: offer.ice_servers,
    iceTransportPolicy: offer.ice_transport_policy,
  };
}

// The phone's answer to that offer. 
export async function answerSessionJoin(sessionId, sdp) {
  await apiRequest(`/sessions/${sessionId}/join/answer/`, { method: 'POST', body: { sdp } });
}
