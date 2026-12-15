function delay(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

const TRANSCRIPT_LINES = [
  'So what we found in the pilot was that teams who met every morning shipped faster.',
  'And the reason, I think, is that nobody waited for the weekly meeting to raise a problem.',
  'When something broke on Tuesday, it was fixed on Tuesday.',
  'That sounds small, but over a quarter it added up to weeks of saved time.',
  'The second thing we noticed was about ownership, not just speed.',
];

export async function waitForSession() {
  await delay(4000);
  return {
    trainerName: 'Jonas',
    trainerLastName: 'Berg',
    boardName: 'PV-0142',
    boardLocation: 'Studio A',
  };
}

export async function acceptInvite() {
  await delay(400);
  return { talkNumber: 3 };
}

function randomWalk(prev, min, max, step) {
  const next = prev + (Math.random() - 0.5) * step;
  return Math.min(max, Math.max(min, next));
}

export function subscribeLiveTalk({ talkNumber, onTick, durationMs = 16000 }) {
  let elapsedMs = 0;
  let x = 2;
  let y = -1;
  const swayHistory = [];
  let transcriptShown = 0;

  const interval = setInterval(() => {
    elapsedMs += 1000;
    x = randomWalk(x, -8, 8, 3);
    y = randomWalk(y, -8, 8, 3);
    swayHistory.push({ t: elapsedMs, x, y });
    if (swayHistory.length > 60) swayHistory.shift();

    if (elapsedMs % 3000 === 0 && transcriptShown < TRANSCRIPT_LINES.length) {
      transcriptShown += 1;
    }

    onTick({
      talkNumber,
      elapsedMs,
      stabilityNow: Math.round(60 + Math.sin(elapsedMs / 4000) * 8),
      swayAreaCm2: Math.round((10 + Math.random() * 2) * 10) / 10,
      swaySpeedMms: Math.round((11 + Math.random() * 2) * 10) / 10,
      timeCentredPct: Math.round(74 + Math.random() * 4),
      swayX: Math.round(x * 10) / 10,
      swayY: Math.round(y * 10) / 10,
      swayHistory: [...swayHistory],
      transcript: TRANSCRIPT_LINES.slice(0, transcriptShown),
      done: elapsedMs >= durationMs,
    });
  }, 1000);

  return () => clearInterval(interval);
}

export async function fetchStabilityResult(talkNumber) {
  await delay(400);
  return {
    talkNumber,
    durationLabel: '4:02',
    stability: 66,
    swayAreaCm2: 10.1,
    swaySpeedMms: 11.8,
    timeCentredPct: 76,
    maxSwayMm: 11,
  };
}

export async function fetchVoiceResult() {
  await delay(2600);
  return {
    voice: 74,
    pitchRange: 78,
    loudness: 84,
    pauseRhythm: 72,
    finalFalls: 81,
  };
}

export async function fetchPastTalks() {
  await delay(300);
  return [
    { talkNumber: 2, durationLabel: '5:02', speech: 70, stability: 62 },
    { talkNumber: 1, durationLabel: '4:10', speech: 68, stability: 60 },
  ];
}

const TARGET_MIN = 60;
const TARGET_MAX = 85;

export async function fetchTalkGraphData(talkNumber) {
  await delay(500);
  const totalSeconds = 242;
  const pointCount = 20;
  let voice = 72;
  let stability = 64;
  const points = Array.from({ length: pointCount }, (_, i) => {
    const t = Math.round((i / (pointCount - 1)) * totalSeconds);
    voice = Math.round(randomWalk(voice, 55, 92, 14));
    stability = Math.round(randomWalk(stability, 50, 88, 12));
    return {
      t,
      voice,
      voiceStatus: voice >= TARGET_MIN && voice <= TARGET_MAX ? 'on' : 'work',
      stability,
      stabilityStatus: stability >= TARGET_MIN && stability <= TARGET_MAX ? 'on' : 'work',
    };
  });

  const words = TRANSCRIPT_LINES.join(' ').split(' ');
  const wordSpacing = totalSeconds / words.length;
  const transcriptWords = words.map((word, i) => ({ word, t: Math.round(i * wordSpacing) }));

  return {
    talkNumber,
    totalSeconds,
    targetMin: TARGET_MIN,
    targetMax: TARGET_MAX,
    points,
    transcriptWords,
  };
}
