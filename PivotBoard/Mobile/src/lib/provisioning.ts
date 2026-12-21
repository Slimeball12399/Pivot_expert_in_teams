// Thin wrapper around @orbital-systems/react-native-esp-idf-provisioning
// (Espressif's provisioning libraries) for the PivotBoard flow:
//
//   1. scan BLE for "PIVOT_*"             searchESPDevices
//   2. open a security-1 session (PoP)    connect
//   3. write server settings              sendData("pivot-config", json)   <- BEFORE Wi-Fi
//   4. scan + send Wi-Fi credentials      scanWifiList / provision
//
// Step 3 must come before step 4: the board stops its provisioning service as
// soon as Wi-Fi provisioning succeeds, which also removes the custom endpoint.
import {
  ESPDevice,
  ESPProvisionManager,
  ESPSecurity,
  ESPTransport,
} from '@orbital-systems/react-native-esp-idf-provisioning';

import { CONFIG_ENDPOINT, DEVICE_PREFIX, parseConfigResponse, PivotConfig, PivotConfigResponse } from './board';

export type WifiNetwork = { ssid: string; rssi: number; secure: boolean };

export async function findBoards(): Promise<ESPDevice[]> {
  try {
    const found = await ESPProvisionManager.searchESPDevices(DEVICE_PREFIX, ESPTransport.ble, ESPSecurity.secure);
    // Same board can be reported twice during one scan.
    const seen = new Set<string>();
    return found.filter((d) => (seen.has(d.name) ? false : (seen.add(d.name), true)));
  } catch (e) {
    // The native layer rejects when nothing was found; treat that as an empty list.
    if (String(e).toLowerCase().includes('not found') || String(e).toLowerCase().includes('no device')) return [];
    throw e;
  }
}

export function stopSearch() {
  try {
    ESPProvisionManager.stopESPDevicesSearch();
  } catch {
    // nothing to stop
  }
}

export async function connectBoard(device: ESPDevice, pop: string): Promise<void> {
  await device.connect(pop, null, null);
}

export async function sendServerConfig(device: ESPDevice, config: PivotConfig): Promise<PivotConfigResponse> {
  const reply = await device.sendData(CONFIG_ENDPOINT, JSON.stringify(config));
  return parseConfigResponse(reply);
}

export async function scanWifi(device: ESPDevice): Promise<WifiNetwork[]> {
  const list = await device.scanWifiList();
  const best = new Map<string, WifiNetwork>();
  for (const n of list) {
    if (!n.ssid) continue;
    const entry = { ssid: n.ssid, rssi: n.rssi, secure: n.auth !== 0 };
    const prev = best.get(n.ssid);
    if (!prev || entry.rssi > prev.rssi) best.set(n.ssid, entry);
  }
  return [...best.values()].sort((a, b) => b.rssi - a.rssi);
}

/**
 * Resolves when the board reports it joined the network; rejects with the reason otherwise.
 * The library may either reject or resolve with a status string on failure (the
 * native side decides), so both are handled.
 */
export async function sendWifi(device: ESPDevice, ssid: string, password: string): Promise<void> {
  const res = await device.provision(ssid, password);
  const status = String(res?.status ?? '').toLowerCase();
  if (/fail|error|disconnect|auth|not found/.test(status)) {
    throw new Error(status);
  }
}

export function disconnect(device: ESPDevice | null) {
  try {
    device?.disconnect();
  } catch {
    // already gone
  }
}

export function signalLabel(rssi: number): string {
  if (rssi >= -55) return 'Strong signal';
  if (rssi >= -70) return 'Good signal';
  return 'Weak signal';
}

/** Plain-language message for a thrown native error. */
export function describeError(e: unknown, fallback: string): string {
  const s = String((e as { message?: string })?.message ?? e).toLowerCase();
  if (s.includes('disconnect')) return 'The board lost the connection. Move closer and try again.';
  if (s.includes('pop') || s.includes('security') || s.includes('session')) {
    return 'The board did not accept the setup code. Check it and try again.';
  }
  if (s.includes('auth') || s.includes('password')) return 'The Wi-Fi password was not accepted.';
  if (s.includes('network not found') || s.includes('ap not found')) return 'The board could not find that network.';
  return fallback;
}
