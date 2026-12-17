import { apiRequest } from './client';

const PAST_STATUSES = ['FINISHED', 'CANCELLED', 'ABORTED', 'DELETED'];
const RECENT_SESSION_COUNT = 3;

const PERIOD_DAYS = {
  '4w': 28,
  '8w': 56,
  '6m': 182,
  all: null,
};

const VOICE_ANALYSIS_FIELDS = [
  { key: 'pitchVariation', label: 'Pitch range', field: 'pitch_range', unit: 'Hz', decimals: 0, domain: [10, 80] },
  {
    key: 'speakingRate',
    label: 'Pace',
    field: 'pace',
    unit: 'syl/s',
    decimals: 1,
    domain: [2.5, 6.5],
    target: [4, 5],
  },
  { key: 'pauses', label: 'Pause rhythm', field: 'pause_rhythm', unit: 's/min', decimals: 1, domain: [0, 30] },
  { key: 'loudness', label: 'Loudness', field: 'loudness', unit: 'dB', decimals: 0, domain: [-40, -10] },
];

function withinPeriod(iso, period) {
  const days = PERIOD_DAYS[period];
  if (days == null || !iso) return true;
  return new Date(iso).getTime() >= Date.now() - days * 24 * 60 * 60 * 1000;
}

function round(value, decimals) {
  if (value == null) return null;
  const factor = 10 ** decimals;
  return Math.round(value * factor) / factor;
}

// A talk's voice tiles (graphs.voice_tiles) as {key: measured value}.
function voiceTileValues(talk) {
  const values = {};
  for (const tile of talk.graphs?.voice_tiles ?? []) values[tile.key] = tile.value;
  return values;
}

function average(items, field) {
  const values = items.map((item) => item?.[field]).filter((value) => value != null);
  if (!values.length) return null;
  return values.reduce((sum, value) => sum + value, 0) / values.length;
}

export async function fetchProgress({ period = '8w' } = {}) {
  const params = PAST_STATUSES.map((status) => `status=${status}`);
  params.push('limit=100', 'offset=0');
  const sessions = await apiRequest(`/sessions/?${params.join('&')}`);

  const inPeriod = sessions.filter((session) => withinPeriod(session.started_at ?? session.scheduled_at, period));
  const counted = inPeriod.filter((session) => session.status === 'FINISHED');
  const notCountedCount = inPeriod.length - counted.length;

  if (!counted.length) {
    return {
      countedCount: 0,
      notCountedCount,
      sinceDate: null,
      speechScore: null,
      stabilityScore: null,
      voiceAnalysis: [],
      trend: [],
    };
  }

  const sessionDetails = await Promise.all(counted.map((session) => apiRequest(`/sessions/${session.id}/`)));

  const trend = sessionDetails
    .slice()
    .reverse()
    .map((session) => ({
      date: session.started_at ?? session.scheduled_at,
      speechScore: average(session.talks, 'voice_score'),
      stabilityScore: average(session.talks, 'stability_score'),
    }))
    .filter((point) => point.speechScore != null || point.stabilityScore != null)
    .map((point) => ({
      ...point,
      speechScore: point.speechScore != null ? Math.round(point.speechScore) : null,
      stabilityScore: point.stabilityScore != null ? Math.round(point.stabilityScore) : null,
    }));

  const recentSessionDetails = sessionDetails.slice(0, RECENT_SESSION_COUNT);
  const earliestSessionDetail = sessionDetails[sessionDetails.length - 1];

  const recentTalkIds = recentSessionDetails.flatMap((session) => session.talks.map((talk) => talk.id));
  const earliestTalkIds = earliestSessionDetail.talks.map((talk) => talk.id);

  const [recentTalks, earliestTalks] = await Promise.all([
    Promise.all(recentTalkIds.map((id) => apiRequest(`/talks/${id}/`))),
    Promise.all(earliestTalkIds.map((id) => apiRequest(`/talks/${id}/`))),
  ]);

  const recentResults = recentTalks.map(voiceTileValues);
  const earliestResults = earliestTalks.map(voiceTileValues);

  const speechScoreRaw = average(recentTalks, 'voice_score');
  const stabilityScoreRaw = average(recentTalks, 'stability_score');
  const voiceAnalysis = VOICE_ANALYSIS_FIELDS
    .map(({ key, label, field, unit, decimals, domain, target }) => ({
      key,
      label,
      unit,
      domain,
      target: target ?? null,
      started: round(average(earliestResults, field), decimals),
      now: round(average(recentResults, field), decimals),
    }))
    .filter((entry) => entry.started != null || entry.now != null);

  return {
    countedCount: counted.length,
    notCountedCount,
    sinceDate: earliestSessionDetail.started_at ?? earliestSessionDetail.scheduled_at,
    speechScore: speechScoreRaw != null ? Math.round(speechScoreRaw) : null,
    stabilityScore: stabilityScoreRaw != null ? Math.round(stabilityScoreRaw) : null,
    voiceAnalysis,
    trend,
  };
}
