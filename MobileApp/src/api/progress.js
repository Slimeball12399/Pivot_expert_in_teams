import { apiRequest } from './client';


const VOICE_MEASURES = [
  { key: 'pitchVariation', from: 'f0_range_q90_q10', label: 'Pitch range', unit: 'Hz', decimals: 0, domain: [10, 80] },
  {
    key: 'speakingRate',
    from: 'mean_speaking_rate',
    label: 'Pace',
    unit: 'syl/s',
    decimals: 1,
    domain: [2.5, 6.5],
    target: [4, 5],
  },
  { key: 'pauses', from: 'pause_frequency', label: 'Pauses', unit: '/min', decimals: 0, domain: [0, 20] },
  { key: 'loudness', from: 'spl_dbfs', label: 'Loudness', unit: 'dB', decimals: 0, domain: [-40, -10] },
];

// The stability measures the breakdown shows. Lower is better for all but
// time centred, so the wording comes from the server's `improved`.
const STABILITY_MEASURES = [
  { key: 'timeCentred', from: 'time_at_centre', label: 'Time centred', unit: '%', decimals: 0, domain: [0, 100] },
  { key: 'swayDeviation', from: 'sway_deviation', label: 'Sway deviation', unit: 'mm', decimals: 1, domain: [0, 20] },
  { key: 'swaySpeed', from: 'sway_speed', label: 'Sway speed', unit: 'mm/s', decimals: 1, domain: [0, 30] },
  { key: 'reactionTime', from: 'reaction_time', label: 'Recovery after a push', unit: 's', decimals: 1, domain: [0, 3] },
];

function steadiness(improved) {
  if (improved === true) return { text: 'Steadier', tone: 'good' };
  if (improved === false) return { text: 'Less steady than before', tone: 'warn' };
  return { text: 'About the same', tone: 'neutral' };
}

function round(value, decimals) {
  if (value == null) return null;
  const factor = 10 ** decimals;
  return Math.round(value * factor) / factor;
}

function score(value) {
  return value != null ? Math.round(value) : null;
}

// One point per counted session, so the chart and the session count match.
export async function fetchProgress({ period = '8w' } = {}) {
  const { progress } = await apiRequest(`/me/progress/?per=session&period=${period}`);
  const points = progress.points ?? [];

  const trend = points
    .filter((point) => point.speech != null || point.stability != null)
    .map((point) => ({
      date: point.date,
      speechScore: score(point.speech),
      stabilityScore: score(point.stability),
    }));

  const byKey = (group) => Object.fromEntries((group ?? []).map((measure) => [measure.key, measure]));
  const voice = byKey(progress.measures?.voice);
  const stability = byKey(progress.measures?.stability);

  const voiceAnalysis = VOICE_MEASURES
    .map(({ key, from, label, unit, decimals, domain, target }) => ({
      key,
      label,
      unit,
      domain,
      target: target ?? null,
      started: round(voice[from]?.first, decimals),
      now: round(voice[from]?.latest, decimals),
    }))
    .filter((entry) => entry.started != null || entry.now != null);

  const stabilityAnalysis = STABILITY_MEASURES
    .map(({ key, from, label, unit, decimals, domain }) => ({
      key,
      label,
      unit,
      domain,
      target: null,
      started: round(stability[from]?.first, decimals),
      now: round(stability[from]?.latest, decimals),
      note: steadiness(stability[from]?.improved ?? null),
    }))
    .filter((entry) => entry.started != null || entry.now != null);

  return {
    countedCount: points.length,
    speechScore: score(progress.latest?.speech),
    stabilityScore: score(progress.latest?.stability),
    voiceAnalysis,
    stabilityAnalysis,
    trend,
  };
}
