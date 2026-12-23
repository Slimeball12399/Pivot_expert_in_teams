import { router, useFocusEffect } from 'expo-router';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Alert } from 'react-native';

import { fetchBoard, resetBoardToken, updateBoardWifi } from '../api/boards';
import { API_HOST } from '../api/client';
import {
  connectBoard, describeConfigError, describeProvisioningError, disconnectBoard,
  findBoards, isExpectedBleTeardown, requestBlePermissions, scanWifi, sendServerConfig, sendWifi,
  signalStrength, stopSearch,
} from '../utils/boardProvisioning';

const HEALTH_CHECK_ATTEMPTS = 15;
const HEALTH_CHECK_INTERVAL_MS = 2000;

function mapNetwork(network) {
  return {
    ssid: network.ssid,
    security: network.secure ? 'Secured' : 'Open',
    signal: signalStrength(network.rssi),
  };
}

export function useChangeBoardWifi(boardId) {
  const deviceRef = useRef(null);

  const [loadingBoard, setLoadingBoard] = useState(true);
  const [loadError, setLoadError] = useState(null);
  const [board, setBoard] = useState(null);

  const [step, setStep] = useState(1);
  const [scanning, setScanning] = useState(false);
  const [scanError, setScanError] = useState(null);
  const [foundDevice, setFoundDevice] = useState(null);
  const [connecting, setConnecting] = useState(false);

  const [networks, setNetworks] = useState([]);
  const [loadingNetworks, setLoadingNetworks] = useState(true);
  const [manualEntry, setManualEntry] = useState(false);
  const [manualSsid, setManualSsid] = useState('');
  const [selectedSsid, setSelectedSsid] = useState(null);
  const [password, setPassword] = useState('');
  const [sending, setSending] = useState(false);

  const [checking, setChecking] = useState(true);
  const [health, setHealth] = useState(null);

  useFocusEffect(
    useCallback(() => {
      let cancelled = false;
      (async () => {
        setLoadingBoard(true);
        try {
          const loaded = await fetchBoard(boardId);
          if (!cancelled) setBoard(loaded);
        } catch {
          if (!cancelled) setLoadError('Could not load this board. Check your connection and try again.');
        } finally {
          if (!cancelled) setLoadingBoard(false);
        }
      })();
      return () => {
        cancelled = true;
        stopSearch();
      };
    }, [boardId]),
  );

  useEffect(() => () => disconnectBoard(deviceRef.current), []);

  async function handleScan() {
    setScanning(true);
    setScanError(null);
    setFoundDevice(null);
    const granted = await requestBlePermissions();
    if (!granted) {
      setScanError('Bluetooth and location permissions are needed to find the board.');
      setScanning(false);
      return;
    }
    try {
      const found = await findBoards();
      const match = found.find((device) => device.name === board.name);
      if (!match) {
        setScanError("Didn't see the board. Make sure you power-cycled it 3 times and try again.");
      } else {
        setFoundDevice(match);
      }
    } catch (error) {
      setScanError(describeProvisioningError(error, 'Could not scan for the board. Check your connection and try again.'));
    } finally {
      setScanning(false);
    }
  }

  async function handleConnect() {
    setConnecting(true);
    try {
      await connectBoard(foundDevice);
      deviceRef.current = foundDevice;
    } catch (error) {
      Alert.alert('Could not connect', describeProvisioningError(error, 'Move closer to the board and try again.'));
      setConnecting(false);
      return;
    }

    let refreshed;
    try {
      refreshed = await resetBoardToken(board.id);
    } catch (error) {
      const message = error?.status === 409
        ? "The server still thinks this board is online. Wait a few seconds after power-cycling it and try again."
        : 'Check your connection and try again.';
      Alert.alert('Could not reset the board\'s token', message);
      setConnecting(false);
      return;
    }

    try {
      const config = await sendServerConfig(foundDevice, {
        deviceId: refreshed.id,
        deviceToken: refreshed.token,
        serverHost: API_HOST,
      });
      if (!config.ok) {
        Alert.alert('The board did not accept the settings', describeConfigError(config.err));
        return;
      }
      setBoard(refreshed);
      setStep(2);
      setLoadingNetworks(true);
      try {
        setNetworks((await scanWifi(foundDevice)).map(mapNetwork));
      } catch {
        Alert.alert('Could not load Wi-Fi networks', 'Check your connection and try again.');
      } finally {
        setLoadingNetworks(false);
      }
    } catch (error) {
      Alert.alert('Could not set up this board', describeProvisioningError(error, 'Check your connection and try again.'));
    } finally {
      setConnecting(false);
    }
  }

  async function handleSave() {
    const ssid = manualEntry ? manualSsid.trim() : selectedSsid;
    if (!ssid) return;
    const device = deviceRef.current;
    setSending(true);
    try {
      try {
        await sendWifi(device, ssid, password);
      } catch (error) {
        // The board drops the Bluetooth link once it has the credentials, so only a real
        // rejection should stop us here. The server health check below is the real proof.
        if (!isExpectedBleTeardown(error)) throw error;
      }
      try {
        await updateBoardWifi(board.id, ssid);
      } catch {}
      setStep(3);
      runHealthCheck();
    } catch (error) {
      Alert.alert('Could not update Wi-Fi', describeProvisioningError(error, 'Check the password and try again.'));
    } finally {
      setSending(false);
    }
  }

  async function runHealthCheck() {
    setChecking(true);
    disconnectBoard(deviceRef.current);
    let latest = board;
    for (let attempt = 0; attempt < HEALTH_CHECK_ATTEMPTS; attempt += 1) {
      try {
        latest = await fetchBoard(board.id);
        if (latest.status !== 'offline') break;
      } catch {}
      await new Promise((resolve) => setTimeout(resolve, HEALTH_CHECK_INTERVAL_MS));
    }
    setBoard(latest);
    setHealth({ wifi: latest.wifiName, serverReachable: latest.status !== 'offline' });
    setChecking(false);
  }

  function handleDone() {
    router.back();
  }

  const selectedNetwork = networks.find((network) => network.ssid === selectedSsid);
  const canSend = manualEntry
    ? manualSsid.trim().length > 0
    : !!selectedNetwork && (password.length > 0 || selectedNetwork.security === 'Open');

  return {
    board,
    loadingBoard,
    loadError,
    step,
    scanning,
    scanError,
    foundDevice,
    connecting,
    handleScan,
    handleConnect,
    networks,
    loadingNetworks,
    manualEntry,
    setManualEntry,
    manualSsid,
    setManualSsid,
    selectedSsid,
    setSelectedSsid,
    password,
    setPassword,
    sending,
    canSend,
    handleSave,
    checking,
    health,
    handleDone,
  };
}
