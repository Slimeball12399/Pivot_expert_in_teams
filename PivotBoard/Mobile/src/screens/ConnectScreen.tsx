import React, { useState } from 'react';
import type { ESPDevice } from '@orbital-systems/react-native-esp-idf-provisioning';

import { Button, Card, Notice, Screen, Text, TextField } from '../components/ui';
import { DEFAULT_POP } from '../lib/board';
import { connectBoard, describeError } from '../lib/provisioning';
import { useTheme } from '../theme';

export function ConnectScreen({
  device,
  onConnected,
  onBack,
}: {
  device: ESPDevice;
  onConnected: () => void;
  onBack: () => void;
}) {
  const t = useTheme();
  const [pop, setPop] = useState(DEFAULT_POP);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const connect = async () => {
    setBusy(true);
    setError(null);
    try {
      await connectBoard(device, pop.trim());
      onConnected();
    } catch (e) {
      setError(describeError(e, 'Could not connect to the board. Move closer and try again.'));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Screen
      step={1}
      title="Connect to the board"
      intro={`You picked ${device.name}. The setup code proves the board is yours.`}
      onBack={onBack}
      footer={<Button label="Connect" icon="lock-closed" onPress={connect} loading={busy} disabled={!pop.trim()} />}
    >
      {error && <Notice tone="error" title="Not connected" message={error} />}
      <Card>
        <TextField
          label="Setup code"
          hint="Printed on the board's label. Leave the default if there is no label."
          value={pop}
          onChangeText={setPop}
          autoCapitalize="none"
          autoCorrect={false}
          secure
        />
      </Card>
      <Card explain eyebrow="What happens" title="An encrypted Bluetooth session">
        <Text color={t.navy}>
          Your phone and the board agree on a key using the setup code. Everything you send next, including your
          Wi-Fi password, is encrypted.
        </Text>
      </Card>
    </Screen>
  );
}
