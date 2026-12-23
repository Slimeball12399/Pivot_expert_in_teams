import { router, useFocusEffect } from 'expo-router';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Alert } from 'react-native';

import { API_HOST } from '../api/client';
import { addBoard, fetchBoard, updateBoardWifi } from '../api/boards';
import {
  connectBoard, describeConfigError, describeProvisioningError, disconnectBoard,
  findBoards, isExpectedBleTeardown, requestBlePermissions, scanWifi, sendServerConfig, sendWifi,
  signalStrength, stopSearch,
} from '../utils/boardProvisioning';

//Bluetooth scan, Wi-Fi hand-off, health check + save.

const HEALTH_CHECK_ATTEMPTS = 15;
const HEALTH_CHECK_INTERVAL_MS = 2000;

function mapNetwork(network) {
  return {
    ssid: network.ssid,
    security: network.secure ? 'Secured' : 'Open',
    signal: signalStrength(network.rssi),
  };
}

export function useAddBoard() {
  const [step, setStep] = useState(1);
  const deviceRef = useRef(null);
 // Step 1: Bluetooth scan
  const [scanning, setScanning] = useState(true);
  const [scanError, setScanError] = useState(null);
  const [foundDevices, setFoundDevices] = useState([]);
// Step 2: Wi-Fi
  const [connecting, setConnecting] = useState(false);
  const [location, setLocation] = useState('');
  const [registering, setRegistering] = useState(false);
  const [board, setBoard] = useState(null);

  const [networks, setNetworks] = useState([]);
  const [loadingNetworks, setLoadingNetworks] = useState(true);
  const [manualEntry, setManualEntry] = useState(false);
  const [manualSsid, setManualSsid] = useState('');
  const [selectedSsid, setSelectedSsid] = useState(null);
  const [password, setPassword] = useState('');
  const [sending, setSending] = useState(false);
 // Step 3: Check + name
  const [checking, setChecking] = useState(true);
  const [health, setHealth] = useState(null);

  useFocusEffect(
    useCallback(() => {
      let cancelled = false;
      (async () => {
        setScanning(true);
        setScanError(null);
        const granted = await requestBlePermissions();
        if (!granted) {
          if (!cancelled) {
            setScanError('Bluetooth and location permissions are needed to find boards.');
            setScanning(false);
          }
          return;
        }
        try {
          const found = await findBoards();
          if (!cancelled) setFoundDevices(found);
        } catch (error) {
          console.warn('[useAddBoard] findBoards failed:', error?.message ?? error);
          if (!cancelled) setScanError('Could not scan for boards. Check your connection and try again.');
        } finally {
          if (!cancelled) setScanning(false);
        }
      })();
      return () => {
        cancelled = true;
        stopSearch();
      };
    }, []),
  );

  useEffect(() => () => disconnectBoard(deviceRef.current), []);

  async function handleConnect(device) {
    setConnecting(true);
    try {
      await connectBoard(device);
      deviceRef.current = device;
      setStep(2);
    } catch (error) {
      Alert.alert('Could not connect', describeProvisioningError(error, 'Move closer to the board and try again.'));
    } finally {
      setConnecting(false);
    }
  }

  async function handleRegisterAndConfigure() {
    const device = deviceRef.current;
    const studio = location.trim() || device.name;
    setRegistering(true);
    try {
      const newBoard = await addBoard(device.name, studio);
      const config = await sendServerConfig(device, {
        deviceId: newBoard.id,
        deviceToken: newBoard.token,
        serverHost: API_HOST,
      });
      if (!config.ok) {
        Alert.alert('The board did not accept the settings', describeConfigError(config.err));
        return;
      }
      setBoard(newBoard);
      setStep(3);
      setLoadingNetworks(true);
      try {
        setNetworks((await scanWifi(device)).map(mapNetwork));
      } catch {
        Alert.alert('Could not load Wi-Fi networks', 'Check your connection and try again.');
      } finally {
        setLoadingNetworks(false);
      }
    } catch (error) {
      Alert.alert('Could not set up this board', describeProvisioningError(error, 'Check your connection and try again.'));
    } finally {
      setRegistering(false);
    }
  }

  async function handleSendToBoard() {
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
      setStep(4);
      runHealthCheck();
    } catch (error) {
      Alert.alert('Could not send Wi-Fi to the board', describeProvisioningError(error, 'Check the password and try again.'));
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
    setHealth({
      wifi: latest.wifiName,
      serverReachable: latest.status !== 'offline',
      sensors: latest.firmwareVersion != null ? 'Reporting' : 'Not reporting yet',
    });
    setChecking(false);
  }

  function handleSkip() {
    router.replace('/(admin)/boards');
  }

  function handleCalibrate() {
    router.replace(
      `/(admin)/boards/${board.id}/calibrate?location=${encodeURIComponent(board.location)}`,
    );
  }

  const selectedNetwork = networks.find((network) => network.ssid === selectedSsid);
  const canSend = manualEntry
    ? manualSsid.trim().length > 0
    : !!selectedNetwork && (password.length > 0 || selectedNetwork.security === 'Open');

  return {
    step,
    scanning,
    scanError,
    foundDevices,
    connecting,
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
    checking,
    health,
    location,
    setLocation,
    registering,
    handleRegisterAndConfigure,
    handleSendToBoard,
    handleSkip,
    handleCalibrate,
  };
}
