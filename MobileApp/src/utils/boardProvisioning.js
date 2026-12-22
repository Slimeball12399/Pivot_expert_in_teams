import {
  ESPProvisionManager,
  ESPSecurity,
  ESPTransport,
} from '@orbital-systems/react-native-esp-idf-provisioning';
import { PermissionsAndroid, Platform } from 'react-native';

//BLE scanning

export const DEVICE_PREFIX = 'PIVOT_';
export const DEFAULT_POP = 'pivot-pop';
export const CONFIG_ENDPOINT = 'pivot-config';
export const DEFAULT_UDP_PORT = 9000;
export const DEFAULT_TCP_PORT = 9001;

export async function requestBlePermissions() {
  if (Platform.OS !== 'android') return true;
  const api = typeof Platform.Version === 'number' ? Platform.Version : parseInt(String(Platform.Version), 10);
  const wanted = api >= 31
    ? [PermissionsAndroid.PERMISSIONS.BLUETOOTH_SCAN, PermissionsAndroid.PERMISSIONS.BLUETOOTH_CONNECT]
    : [PermissionsAndroid.PERMISSIONS.ACCESS_FINE_LOCATION];
  const result = await PermissionsAndroid.requestMultiple(wanted);
  return wanted.every((permission) => result[permission] === PermissionsAndroid.RESULTS.GRANTED);
}

export async function findBoards() {
  try {
    const found = await ESPProvisionManager.searchESPDevices(DEVICE_PREFIX, ESPTransport.ble, ESPSecurity.secure);
    const seen = new Set();
    return found.filter((device) => (seen.has(device.name) ? false : (seen.add(device.name), true)));
  } catch (error) {
    const message = String(error).toLowerCase();
    if (message.includes('not found') || message.includes('no device')) return [];
    throw error;
  }
}

export function stopSearch() {
  try {
    ESPProvisionManager.stopESPDevicesSearch();
  } catch {}
}

export async function connectBoard(device) {
  await device.connect(DEFAULT_POP, null, null);
}

export async function sendServerConfig(device, { deviceId, deviceToken, serverHost }) {
  const body = JSON.stringify({
    device_id: deviceId,
    device_token: deviceToken,
    server_host: serverHost,
    udp_port: DEFAULT_UDP_PORT,
    tcp_port: DEFAULT_TCP_PORT,
  });
  const raw = await device.sendData(CONFIG_ENDPOINT, body);
  try {
    const reply = JSON.parse(raw);
    return { ok: reply.ok === true, err: typeof reply.err === 'string' ? reply.err : undefined };
  } catch {
    return { ok: false, err: 'unreadable reply' };
  }
}

export function describeConfigError(err) {
  switch (err) {
    case 'fields':
      return 'The board rejected the values. Check the device ID, token and server address.';
    case 'json':
    case 'empty':
      return 'The board could not read the settings. Try again.';
    default:
      return 'The board did not confirm the settings. Try again.';
  }
}

export async function scanWifi(device) {
  const list = await device.scanWifiList();
  const best = new Map();
  for (const network of list) {
    if (!network.ssid) continue;
    const entry = { ssid: network.ssid, rssi: network.rssi, secure: network.auth !== 0 };
    const prev = best.get(network.ssid);
    if (!prev || entry.rssi > prev.rssi) best.set(network.ssid, entry);
  }
  return [...best.values()].sort((a, b) => b.rssi - a.rssi);
}

export function validateWifiCredentials(ssid, password, open) {
  if (ssid.trim().length === 0) return 'Choose a network or type its name.';
  if (!open && (password.length < 8 || password.length > 64)) return 'Wi-Fi passwords are 8 to 64 characters.';
  return null;
}

// The board frees its Bluetooth memory as soon as it has stored the credentials, so the
// link usually drops before it can confirm. That is the firmware working as designed
export function isExpectedBleTeardown(error) {
  const message = String(error?.message ?? error).toLowerCase();
  return /disconnect|not connected|gatt|peripheral|timed out/.test(message);
}

export async function sendWifi(device, ssid, password) {
  const result = await device.provision(ssid, password);
  const status = String(result?.status ?? '').toLowerCase();
  // 'disconnect' is deliberately not treated as a failure here; see isExpectedBleTeardown.
  if (/fail|error|auth|not found/.test(status)) throw new Error(status);
}

export function disconnectBoard(device) {
  try {
    device?.disconnect();
  } catch {}
}

export function signalStrength(rssi) {
  if (rssi >= -55) return 'strong';
  if (rssi >= -70) return 'good';
  return 'weak';
}

export function describeProvisioningError(error, fallback) {
  const message = String(error?.message ?? error).toLowerCase();
  if (message.includes('disconnect')) return 'The board lost the connection. Move closer and try again.';
  if (message.includes('pop') || message.includes('security') || message.includes('session')) {
    return 'The board did not accept the setup code. Check it and try again.';
  }
  if (message.includes('auth') || message.includes('password')) return 'The Wi-Fi password was not accepted.';
  if (message.includes('network not found') || message.includes('ap not found')) {
    return 'The board could not find that network.';
  }
  return fallback;
}
