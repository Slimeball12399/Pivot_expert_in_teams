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

  const measures = {};
  for (const measure of progress.measures?.voice ?? []) measures[measure.key] = measure;

  const voiceAnalysis = VOICE_MEASURES
    .map(({ key, from, label, unit, decimals, domain, target }) => ({
      key,
      label,
      unit,
      domain,
      target: target ?? null,
      started: round(measures[from]?.first, decimals),
      now: round(measures[from]?.latest, decimals),
    }))
    .filter((entry) => entry.started != null || entry.now != null);

  return {
    countedCount: points.length,
    speechScore: score(progress.latest?.speech),
    stabilityScore: score(progress.latest?.stability),
    voiceAnalysis,
    trend,
  };
}
