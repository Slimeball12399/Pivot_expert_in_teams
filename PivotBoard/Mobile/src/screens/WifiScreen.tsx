import React, { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, View } from 'react-native';
import type { ESPDevice } from '@orbital-systems/react-native-esp-idf-provisioning';

import { Badge, Button, Card, ListItem, Notice, Screen, Text, TextField } from '../components/ui';
import { describeError, scanWifi, sendWifi, signalLabel, WifiNetwork } from '../lib/provisioning';
import { validateWifi } from '../lib/validation';
import { space, useTheme } from '../theme';

export function WifiScreen({
  device,
  onDone,
  onBack,
  onLost,
}: {
  device: ESPDevice;
  onDone: (ssid: string) => void;
  onBack: () => void;
  onLost: () => void;
}) {
  const t = useTheme();
  const [networks, setNetworks] = useState<WifiNetwork[] | null>(null);
  const [scanning, setScanning] = useState(false);
  const [ssid, setSsid] = useState('');
  const [open, setOpen] = useState(false);
  const [manual, setManual] = useState(false);
  const [password, setPassword] = useState('');
  const [fieldError, setFieldError] = useState<string | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const scan = useCallback(async () => {
    setScanning(true);
    try {
      setNetworks(await scanWifi(device));
    } catch (e) {
      const msg = describeError(e, 'The board could not list networks. You can type the name instead.');
      if (msg.includes('lost the connection')) onLost();
      else {
        setNetworks([]);
        setFailure(msg);
      }
    } finally {
      setScanning(false);
    }
  }, [device, onLost]);

  useEffect(() => {
    scan();
  }, [scan]);

  const pick = (n: WifiNetwork) => {
    setSsid(n.ssid);
    setOpen(!n.secure);
    setManual(false);
    setFieldError(null);
  };

  const join = async () => {
    setFailure(null);
    const err = validateWifi(ssid, password, open);
    setFieldError(err);
    if (err) return;
    setBusy(true);
    try {
      await sendWifi(device, ssid.trim(), open ? '' : password);
      onDone(ssid.trim());
    } catch (e) {
      setFailure(describeError(e, 'The board could not join that network. Check the password and try again.'));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Screen
      step={3}
      title="Choose your Wi-Fi"
      intro="The board needs a 2.4 GHz network. It reports back once it has joined."
      onBack={onBack}
      footer={<Button label="Join network" icon="wifi" onPress={join} loading={busy} disabled={!ssid.trim()} />}
    >
      {failure && <Notice tone="error" title="Not connected" message={failure} />}
      {busy && <Notice tone="warning" title="Joining…" message="This can take up to 30 seconds. Keep the app open." />}

      <Card eyebrow="Networks the board can see" style={{ paddingHorizontal: space[4] }}>
        {scanning && (
          <View style={{ flexDirection: 'row', alignItems: 'center', gap: space[3], paddingVertical: space[4] }}>
            <ActivityIndicator color={t.ink} />
            <Text>Scanning…</Text>
          </View>
        )}
        {!scanning && networks?.length === 0 && (
          <Text muted style={{ paddingVertical: space[2] }}>
            No networks found.
          </Text>
        )}
        {!scanning &&
          networks?.map((n) => (
            <ListItem
              key={n.ssid}
              icon="wifi"
              title={n.ssid}
              meta={`${signalLabel(n.rssi)} · ${n.secure ? 'Password' : 'Open'}`}
              selected={!manual && n.ssid === ssid}
              onPress={() => pick(n)}
            />
          ))}
        <View style={{ flexDirection: 'row', gap: space[3], marginTop: space[3] }}>
          <View style={{ flex: 1 }}>
            <Button label="Scan again" icon="arrow-path" variant="quiet" onPress={scan} disabled={scanning || busy} />
          </View>
          <View style={{ flex: 1 }}>
            <Button
              label="Type a name"
              variant="quiet"
              onPress={() => {
                setManual(true);
                setSsid('');
                setOpen(false);
              }}
              disabled={busy}
            />
          </View>
        </View>
      </Card>

      {(manual || ssid !== '') && (
        <Card>
          {manual ? (
            <TextField label="Network name" value={ssid} onChangeText={setSsid} autoCapitalize="none" autoCorrect={false} />
          ) : (
            <View style={{ marginBottom: space[4], gap: space[1] }}>
              <Text variant="small" style={{ fontWeight: '600' }}>
                Network
              </Text>
              <View style={{ flexDirection: 'row', alignItems: 'center', gap: space[2] }}>
                <Text variant="statement">{ssid}</Text>
                {open && <Badge tone="warning" label="Open" />}
              </View>
            </View>
          )}
          {!open && (
            <TextField
              label="Wi-Fi password"
              value={password}
              onChangeText={setPassword}
              autoCapitalize="none"
              autoCorrect={false}
              secure
              error={fieldError}
            />
          )}
          {open && fieldError && <Notice tone="error" title="Check the network" message={fieldError} />}
        </Card>
      )}
    </Screen>
  );
}
