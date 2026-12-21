// Pivot Setup: provisions a PivotBoard over BLE.
//   Board -> Connect -> Server -> Wi-Fi -> Done
import React, { useCallback, useEffect, useRef, useState } from 'react';
import type { ESPDevice } from '@orbital-systems/react-native-esp-idf-provisioning';

import { disconnect } from './lib/provisioning';
import { PivotConfig } from './lib/board';
import { ScanScreen } from './screens/ScanScreen';
import { ConnectScreen } from './screens/ConnectScreen';
import { ServerScreen } from './screens/ServerScreen';
import { WifiScreen } from './screens/WifiScreen';
import { DoneScreen } from './screens/DoneScreen';

type Step =
  | { name: 'scan' }
  | { name: 'connect'; device: ESPDevice }
  | { name: 'server'; device: ESPDevice }
  | { name: 'wifi'; device: ESPDevice; config: PivotConfig }
  | { name: 'done'; deviceName: string; ssid: string; config: PivotConfig };

export default function App() {
  const [step, setStep] = useState<Step>({ name: 'scan' });
  const connected = useRef<ESPDevice | null>(null);

  const restart = useCallback(() => {
    disconnect(connected.current);
    connected.current = null;
    setStep({ name: 'scan' });
  }, []);

  useEffect(() => () => disconnect(connected.current), []);

  switch (step.name) {
    case 'scan':
      return <ScanScreen onPick={(device) => setStep({ name: 'connect', device })} />;
    case 'connect':
      return (
        <ConnectScreen
          device={step.device}
          onBack={restart}
          onConnected={() => {
            connected.current = step.device;
            setStep({ name: 'server', device: step.device });
          }}
        />
      );
    case 'server':
      return (
        <ServerScreen
          device={step.device}
          onBack={restart}
          onSaved={(config) => setStep({ name: 'wifi', device: step.device, config })}
          onLost={restart}
        />
      );
    case 'wifi':
      return (
        <WifiScreen
          device={step.device}
          onBack={() => setStep({ name: 'server', device: step.device })}
          onDone={(ssid) => {
            disconnect(step.device);
            connected.current = null;
            setStep({ name: 'done', deviceName: step.device.name, ssid, config: step.config });
          }}
          onLost={restart}
        />
      );
    case 'done':
      return <DoneScreen deviceName={step.deviceName} ssid={step.ssid} config={step.config} onAnother={restart} />;
  }
}
