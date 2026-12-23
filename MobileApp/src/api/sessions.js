import { apiRequest } from './client';

const PAST_STATUSES = ['FINISHED', 'CANCELLED', 'ABORTED', 'DELETED'];

function buildQuery({ limit, offset }) {
  const params = PAST_STATUSES.map((status) => `status=${status}`);
  params.push(`limit=${limit}`, `offset=${offset}`);
  return params.join('&');
}

function averageScore(talks, field) {
  const scores = talks.map((talk) => talk[field]).filter((score) => score != null);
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
  const [days, hours, minutes, seconds] = match.slice(1).map(Number);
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
    speechScore: averageScore(talks, 'voice_score'),
    stabilityScore: averageScore(talks, 'stability_score'),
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

// A graphs tile list
function tileField(tiles, field) {
  const byKey = {};
  for (const tile of tiles ?? []) byKey[tile.key] = tile[field] ?? null;
  return byKey;
}

function mapTalk(talk) {
  // Voice shows each measure's score, stability its measured value.
  const voice = tileField(talk.graphs?.voice_tiles, 'score');
  const stability = tileField(talk.graphs?.stability_tiles, 'value');
  return {
    id: talk.id,
    number: talk.number ?? null,
    status: talk.status,
    startedAt: talk.started_at,
    durationMinutes: parseDurationMinutes(talk.duration),
    speechScore: talk.voice_score != null ? Math.round(talk.voice_score) : null,
    stabilityScore: talk.stability_score != null ? Math.round(talk.stability_score) : null,
    voiceMeasures: {
      pitchRange: voice.pitch_range ?? null,
      loudness: voice.loudness ?? null,
      pauseRhythm: voice.pause_rhythm ?? null,
      pace: voice.pace ?? null,
    },
    stabilityMeasures: {
      swayDeviationMm: stability.sway_deviation ?? null,
      swaySpeedMms: stability.sway_speed ?? null,
      timeAtCentrePct: stability.time_at_centre ?? null,
      maxDeviationMm: stability.max_deviation ?? null,
    },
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

// A talk's voice and stability score over time. Points are [seconds from the
// talk's start, score]; [seconds, null] is a pause, so the line breaks there.
export async function fetchTalkGraphs(talkId) {
  const talk = await apiRequest(`/talks/${talkId}/`);
  const graphs = talk.graphs ?? {};
  return {
    lengthSeconds: graphs.talk?.length ?? 0,
    target: graphs.voice_config?.target ?? null,
    voicePoints: graphs.voice_config?.points ?? [],
    stabilityPoints: graphs.stability_config?.points ?? [],
  };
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
    boardName: session.board?.name ?? null,
    boardLocation: session.board?.studio ?? null,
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
