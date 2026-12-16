import * as ScreenOrientation from 'expo-screen-orientation';
import { useEffect, useState } from 'react';
import { useWindowDimensions } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { fetchTalkGraphData } from '../api/train';

const BODY_PADDING = 20;
const CARD_PADDING = 16;

export function useTalkGraphs({ visible, talkId, talkNumber }) {
  const [data, setData] = useState(null);
  const [nowSeconds, setNowSeconds] = useState(0);
  const { width, height } = useWindowDimensions();
  const insets = useSafeAreaInsets();
  // Landscape safe-area insets (camera cutout, rounded corners) aren't in useWindowDimensions.
  const chartWidth = Math.max(width, height) - (BODY_PADDING + CARD_PADDING) * 2 - insets.left - insets.right;

  useEffect(() => {
    if (!visible || !talkId) return undefined;
    let cancelled = false;
    ScreenOrientation.lockAsync(ScreenOrientation.OrientationLock.LANDSCAPE);
    (async () => {
      const result = await fetchTalkGraphData(talkId, talkNumber);
      if (!cancelled) setData(result);
    })();
    return () => {
      cancelled = true;
      setData(null);
      setNowSeconds(0);
      ScreenOrientation.lockAsync(ScreenOrientation.OrientationLock.PORTRAIT_UP);
    };
  }, [visible, talkId, talkNumber]);

  function handleScrub(locationX) {
    if (!data) return;
    const ratio = Math.min(1, Math.max(0, locationX / chartWidth));
    setNowSeconds(Math.round(ratio * data.totalSeconds));
  }

  return { data, nowSeconds, chartWidth, handleScrub };
}
