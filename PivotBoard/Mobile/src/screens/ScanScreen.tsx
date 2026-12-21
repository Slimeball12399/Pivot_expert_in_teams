import React, { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, Linking, View } from 'react-native';
import type { ESPDevice } from '@orbital-systems/react-native-esp-idf-provisioning';

import { Button, Card, ListItem, Notice, Screen, Text } from '../components/ui';
import { requestBlePermissions } from '../lib/permissions';
import { describeError, findBoards, stopSearch } from '../lib/provisioning';
import { space, useTheme } from '../theme';

type State =
  | { kind: 'scanning' }
  | { kind: 'denied' }
  | { kind: 'error'; message: string }
  | { kind: 'results'; devices: ESPDevice[] };

export function ScanScreen({ onPick }: { onPick: (d: ESPDevice) => void }) {
  const t = useTheme();
  const [state, setState] = useState<State>({ kind: 'scanning' });

  const scan = useCallback(async () => {
    setState({ kind: 'scanning' });
    if (!(await requestBlePermissions())) {
      setState({ kind: 'denied' });
      return;
    }
    try {
      setState({ kind: 'results', devices: await findBoards() });
    } catch (e) {
      setState({ kind: 'error', message: describeError(e, 'Bluetooth search failed. Check that Bluetooth is on.') });
    }
  }, []);

  useEffect(() => {
    scan();
    return stopSearch;
  }, [scan]);

  return (
    <Screen
      step={0}
      title="Set up your board"
      intro="Switch the board on and keep your phone close to it. We will connect over Bluetooth and give it your Wi-Fi."
      footer={
        <Button
          label={state.kind === 'scanning' ? 'Searching…' : 'Search again'}
          icon="arrow-path"
          variant="quiet"
          onPress={scan}
          disabled={state.kind === 'scanning'}
        />
      }
    >
      {state.kind === 'scanning' && (
        <Card>
          <View style={{ flexDirection: 'row', alignItems: 'center', gap: space[3] }}>
            <ActivityIndicator color={t.ink} />
            <Text>Looking for Pivot boards nearby…</Text>
          </View>
        </Card>
      )}

      {state.kind === 'denied' && (
        <>
          <Notice
            tone="warning"
            title="Bluetooth permission needed"
            message="Pivot Setup uses Bluetooth only to find and set up your board."
          />
          <Button label="Open settings" variant="secondary" onPress={() => Linking.openSettings()} />
        </>
      )}

      {state.kind === 'error' && <Notice tone="error" title="Search failed" message={state.message} />}

      {state.kind === 'results' && state.devices.length === 0 && (
        <Card explain eyebrow="No board found" title="Is the board in setup mode?">
          <Text color={t.navy}>
            A new board is ready right away. A board that is already set up opens setup for 5 minutes after you
            switch it on, or by itself when it cannot reach Wi-Fi for 3 minutes.
          </Text>
        </Card>
      )}

      {state.kind === 'results' && state.devices.length > 0 && (
        <Card eyebrow={`${state.devices.length} found`} style={{ paddingHorizontal: space[4] }}>
          {state.devices.map((d) => (
            <ListItem key={d.name} icon="signal" title={d.name} meta="Pivot board · ready to set up" onPress={() => onPick(d)} />
          ))}
        </Card>
      )}
    </Screen>
  );
}
