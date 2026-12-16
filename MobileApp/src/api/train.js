import { fetchTalkVoiceTimeline } from './sessions';

const TARGET_MIN = 60;
const TARGET_MAX = 85;

// Voice timeline (GET /talks/<id>/ -> partial_voice_results). 
export async function fetchTalkGraphData(talkId, talkNumber) {
  const timeline = await fetchTalkVoiceTimeline(talkId);
  const totalSeconds = timeline.length ? timeline[timeline.length - 1].t : 0;
  const points = timeline.map(({ t, voiceScore }) => ({
    t,
    voice: voiceScore,
    voiceStatus: voiceScore != null && voiceScore >= TARGET_MIN && voiceScore <= TARGET_MAX ? 'on' : 'work',
  }));

  return {
    talkNumber,
    totalSeconds,
    targetMin: TARGET_MIN,
    targetMax: TARGET_MAX,
    points,
    transcriptWords: [],
  };
}
