import React from 'react';
import { View } from 'react-native';

import { Icon } from '../components/Icon';
import { Badge, Button, Card, Screen, Text } from '../components/ui';
import { PivotConfig } from '../lib/board';
import { radius, space, useTheme } from '../theme';

function Row({ label, value }: { label: string; value: string }) {
  const t = useTheme();
  return (
    <View
      style={{
        flexDirection: 'row',
        justifyContent: 'space-between',
        paddingVertical: space[2],
        borderBottomWidth: 1,
        borderBottomColor: t.line,
      }}
    >
      <Text muted>{label}</Text>
      <Text style={{ fontWeight: '600' }}>{value}</Text>
    </View>
  );
}

export function DoneScreen({
  deviceName,
  ssid,
  config,
  onAnother,
}: {
  deviceName: string;
  ssid: string;
  config: PivotConfig;
  onAnother: () => void;
}) {
  const t = useTheme();
  return (
    <Screen title="Your board is set up" footer={<Button label="Set up another board" variant="quiet" onPress={onAnother} />}>
      <View
        style={{
          width: 64,
          height: 64,
          borderRadius: radius.lg,
          backgroundColor: t.successSoft,
          alignItems: 'center',
          justifyContent: 'center',
          marginBottom: space[4],
        }}
      >
        <Icon name="check" size={32} color={t.successText} />
      </View>
      <Text variant="statement" style={{ marginBottom: space[6] }}>
        {deviceName} joined {ssid}. It now connects to the Pivot server on its own.
      </Text>

      <Card eyebrow="Summary">
        <View style={{ marginBottom: space[2] }}>
          <Badge tone="success" label="Wi-Fi connected" />
        </View>
        <Row label="Board" value={deviceName} />
        <Row label="Wi-Fi" value={ssid} />
        <Row label="Device ID" value={String(config.device_id)} />
        <Row label="Server" value={config.server_host} />
        <Row label="Ports (UDP / TCP)" value={`${config.udp_port} / ${config.tcp_port}`} />
      </Card>

      <Card explain eyebrow="What happens next" title="Start a session from the web app">
        <Text color={t.navy}>
          The board shows as online on the server within a few seconds. Bluetooth setup switches off and comes back
          only if the board cannot reach Wi-Fi for 3 minutes.
        </Text>
      </Card>
    </Screen>
  );
}
