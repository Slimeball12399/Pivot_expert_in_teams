import { BottomSheet } from '../components/BottomSheet';
import { InviteSheetContent } from '../components/InviteSheetContent';
import { ScreenContainer } from '../components/ScreenContainer';
import { TrainBetweenTalksView } from '../components/TrainBetweenTalksView';
import { TrainLiveView } from '../components/TrainLiveView';
import { TrainWaitingView } from '../components/TrainWaitingView';
import { useTrain } from '../hooks/useTrain';

export function TrainScreen() {
  const { phase, invite, live, lastResult, talks, sessionElapsedMs, handleAccept, handleDecline } = useTrain();

  return (
    <ScreenContainer scroll edges={['top', 'left', 'right']}>
      {(phase === 'waiting' || phase === 'invited') && <TrainWaitingView />}
      {phase === 'live' && <TrainLiveView live={live} invite={invite} />}
      {(phase === 'analysing' || phase === 'between') && (
        <TrainBetweenTalksView
          analysing={phase === 'analysing'}
          invite={invite}
          lastResult={lastResult}
          talks={talks}
          sessionElapsedMs={sessionElapsedMs}
        />
      )}

      <BottomSheet visible={phase === 'invited'} onClose={handleDecline}>
        {invite && <InviteSheetContent invite={invite} onAccept={handleAccept} onDecline={handleDecline} />}
      </BottomSheet>
    </ScreenContainer>
  );
}
