import React, { useState } from 'react';
import { View } from 'react-native';
import type { ESPDevice } from '@orbital-systems/react-native-esp-idf-provisioning';

import { Button, Card, Notice, Screen, TextField } from '../components/ui';
import { DEFAULT_TCP_PORT, DEFAULT_UDP_PORT, describeConfigError, PivotConfig } from '../lib/board';
import { describeError, sendServerConfig } from '../lib/provisioning';
import { ServerErrors, ServerForm, validateServer } from '../lib/validation';
import { space } from '../theme';

export function ServerScreen({
  device,
  onSaved,
  onBack,
  onLost,
}: {
  device: ESPDevice;
  onSaved: (config: PivotConfig) => void;
  onBack: () => void;
  onLost: () => void;
}) {
  const [form, setForm] = useState<ServerForm>({
    deviceId: '',
    token: '',
    host: '',
    udpPort: String(DEFAULT_UDP_PORT),
    tcpPort: String(DEFAULT_TCP_PORT),
  });
  const [errors, setErrors] = useState<ServerErrors>({});
  const [showPorts, setShowPorts] = useState(false);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);

  const set = (k: keyof ServerForm) => (v: string) => setForm((f) => ({ ...f, [k]: v }));

  const save = async () => {
    setFailure(null);
    const { errors: errs, config } = validateServer(form);
    setErrors(errs);
    if (!config) {
      if (errs.udpPort || errs.tcpPort) setShowPorts(true);
      return;
    }
    setBusy(true);
    try {
      const res = await sendServerConfig(device, config);
      if (res.ok) onSaved(config);
      else setFailure(describeConfigError(res.err));
    } catch (e) {
      const msg = describeError(e, 'The board did not answer. Try again.');
      if (msg.includes('lost the connection')) onLost();
      else setFailure(msg);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Screen
      step={2}
      title="Link it to your server"
      intro="Enter the details from the Pivot server's device page. The board uses them to send its measurements."
      onBack={onBack}
      footer={<Button label="Save to board" icon="server-stack" onPress={save} loading={busy} />}
    >
      {failure && <Notice tone="error" title="Not saved" message={failure} />}
      <Card>
        <TextField
          label="Device ID"
          hint="A number, for example 1."
          value={form.deviceId}
          onChangeText={set('deviceId')}
          keyboardType="number-pad"
          error={errors.deviceId}
        />
        <TextField
          label="Device token"
          hint="Stays on the board. It is never sent over the network."
          value={form.token}
          onChangeText={set('token')}
          autoCapitalize="none"
          autoCorrect={false}
          secure
          error={errors.token}
        />
        <TextField
          label="Server address"
          hint="Host name or IP address, without http://"
          value={form.host}
          onChangeText={set('host')}
          autoCapitalize="none"
          autoCorrect={false}
          keyboardType="url"
          placeholder="192.168.1.20"
          error={errors.host}
        />
        {showPorts ? (
          <View style={{ flexDirection: 'row', gap: space[3] }}>
            <View style={{ flex: 1 }}>
              <TextField
                label="Live port (UDP)"
                value={form.udpPort}
                onChangeText={set('udpPort')}
                keyboardType="number-pad"
                error={errors.udpPort}
              />
            </View>
            <View style={{ flex: 1 }}>
              <TextField
                label="Data port (TCP)"
                value={form.tcpPort}
                onChangeText={set('tcpPort')}
                keyboardType="number-pad"
                error={errors.tcpPort}
              />
            </View>
          </View>
        ) : (
          <Button
            label={`Ports ${form.udpPort} / ${form.tcpPort} · Change`}
            variant="quiet"
            onPress={() => setShowPorts(true)}
          />
        )}
      </Card>
    </Screen>
  );
}
