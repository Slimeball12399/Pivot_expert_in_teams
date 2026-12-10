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

function mapTalk(talk) {
  return {
    id: talk.id,
    status: talk.status,
    startedAt: talk.started_at,
    durationMinutes: parseDurationMinutes(talk.duration),
    speechScore: talk.voice_score != null ? Math.round(talk.voice_score) : null,
  };
}

export async function fetchSessionDetail(sessionId) {
  const session = await apiRequest(`/sessions/${sessionId}/`);
  return {
    ...mapSession(session, session.talks),
    talks: session.talks.map(mapTalk),
  };
}
