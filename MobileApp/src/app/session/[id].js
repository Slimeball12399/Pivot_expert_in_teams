import { useLocalSearchParams } from 'expo-router';

import { SessionDetailScreen } from '../../screens/SessionDetailScreen';

export default function SessionDetail() {
  const { id } = useLocalSearchParams();
  return <SessionDetailScreen sessionId={id} />;
}
