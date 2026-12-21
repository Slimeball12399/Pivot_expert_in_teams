// Form validation mirroring the firmware's checks in onPivotConfig().
import { DEVICE_TOKEN_MAX, PivotConfig, SERVER_HOST_MAX } from './board';

export type ServerForm = {
  deviceId: string;
  token: string;
  host: string;
  udpPort: string;
  tcpPort: string;
};

export type ServerErrors = Partial<Record<keyof ServerForm, string>>;

const U32_MAX = 4294967295;

function port(v: string): number | null {
  if (!/^\d{1,5}$/.test(v.trim())) return null;
  const n = Number(v);
  return n >= 1 && n <= 65535 ? n : null;
}

function utf8Length(s: string): number {
  let n = 0;
  for (const ch of s) {
    const c = ch.codePointAt(0) ?? 0;
    n += c < 0x80 ? 1 : c < 0x800 ? 2 : c < 0x10000 ? 3 : 4;
  }
  return n;
}

export function validateServer(f: ServerForm): { errors: ServerErrors; config?: PivotConfig } {
  const errors: ServerErrors = {};
  const id = Number(f.deviceId.trim());
  if (!/^\d+$/.test(f.deviceId.trim()) || id < 1 || id > U32_MAX) {
    errors.deviceId = 'Enter the device number from the server, 1 or higher.';
  }
  const token = f.token;
  if (token.length === 0) errors.token = 'Enter the device token from the server.';
  else if (utf8Length(token) > DEVICE_TOKEN_MAX) errors.token = `Use at most ${DEVICE_TOKEN_MAX} characters.`;

  const host = f.host.trim();
  if (host.length === 0) errors.host = 'Enter the server address, like 192.168.1.20.';
  else if (/\s|\/|:/.test(host)) errors.host = 'Enter only the host name or IP, without http:// or a port.';
  else if (utf8Length(host) > SERVER_HOST_MAX) errors.host = `Use at most ${SERVER_HOST_MAX} characters.`;

  const udp = port(f.udpPort);
  const tcp = port(f.tcpPort);
  if (udp === null) errors.udpPort = 'Enter a port from 1 to 65535.';
  if (tcp === null) errors.tcpPort = 'Enter a port from 1 to 65535.';

  if (Object.keys(errors).length > 0) return { errors };
  return {
    errors,
    config: { device_id: id, device_token: token, server_host: host, udp_port: udp!, tcp_port: tcp! },
  };
}

export function validateWifi(ssid: string, password: string, open: boolean): string | null {
  if (ssid.trim().length === 0) return 'Choose a network or type its name.';
  if (utf8Length(ssid) > 32) return 'Wi-Fi names are at most 32 bytes.';
  if (!open && (password.length < 8 || password.length > 64)) return 'Wi-Fi passwords are 8 to 64 characters.';
  return null;
}
