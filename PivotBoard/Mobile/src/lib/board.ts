// What the PivotBoard firmware expects. Keep in sync with:
//   include/build_config.h  (BLE_PROV_POP, BLE_PROV_ENDPOINT, DEFAULT_*_PORT)
//   src/net/ble_prov.cpp     (service name, pivot-config JSON, response)
//   src/storage/config_schema.h (DEVICE_TOKEN_MAX, SERVER_HOST_MAX)

/** BLE service name is "PIVOT_" + last 3 bytes of the Wi-Fi MAC, e.g. PIVOT_A1B2C3. */
export const DEVICE_PREFIX = 'PIVOT_';

/** Proof of possession for security 1. Firmware TODO: make it per device (label/QR). */
export const DEFAULT_POP = 'pivot-pop';

/** Custom protocomm endpoint registered by the firmware. */
export const CONFIG_ENDPOINT = 'pivot-config';

export const DEFAULT_UDP_PORT = 9000;
export const DEFAULT_TCP_PORT = 9001;
export const DEVICE_TOKEN_MAX = 64;
export const SERVER_HOST_MAX = 64;

/** Body of the pivot-config request, exactly the keys onPivotConfig() reads. */
export type PivotConfig = {
  device_id: number;
  device_token: string;
  server_host: string;
  udp_port: number;
  tcp_port: number;
};

/** Firmware answers {"ok":true} or {"ok":false,"err":"empty"|"json"|"fields"}. */
export type PivotConfigResponse = { ok: boolean; err?: string };

export function parseConfigResponse(raw: string): PivotConfigResponse {
  try {
    const v = JSON.parse(raw) as Partial<PivotConfigResponse>;
    return { ok: v.ok === true, err: typeof v.err === 'string' ? v.err : undefined };
  } catch {
    return { ok: false, err: 'unreadable reply' };
  }
}

export function describeConfigError(err?: string): string {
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
