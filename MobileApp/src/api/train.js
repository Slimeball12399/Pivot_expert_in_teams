import { fetchTalkGraphs } from './sessions';

// Voice and stability over the talk (GET /talks/<id>/ -> graphs).
export async function fetchTalkGraphData(talkId, talkNumber) {
  const graphs = await fetchTalkGraphs(talkId);
  return {
    talkNumber,
    totalSeconds: graphs.lengthSeconds,
    targetMin: graphs.target?.low ?? 50,
    targetMax: graphs.target?.high ?? 100,
    voicePoints: graphs.voicePoints,
    stabilityPoints: graphs.stabilityPoints,
  };
}
