import { apiRequest } from './client';

function delay(ms = 900) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function relativeTime(iso) {
  if (!iso) return null;
  const minutes = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  if (minutes < 1) return 'just now';
  if (minutes < 60) return `${minutes} minute${minutes === 1 ? '' : 's'} ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} hour${hours === 1 ? '' : 's'} ago`;
  const days = Math.round(hours / 24);
  return `${days} day${days === 1 ? '' : 's'} ago`;
}

function mapBoard(board) {
  return {
    id: board.id,
    name: board.name,
    location: board.studio,
    status: board.status,
    wifiName: board.wifi || null,
    lastSeen: board.status === 'offline' ? relativeTime(board.last_online_at) : null,
    firmwareVersion: board.firmware_version,
    calibratedAt: board.calibrated_at,
    // Who the board is in a session with, when it is in one.
    liveSessionTrainer: board.live_session?.trainer || null,
  };
}

export async function fetchBoards() {
  const boards = await apiRequest('/boards/');
  return boards.map(mapBoard);
}

export async function fetchBoard(boardId) {
  const board = await apiRequest(`/boards/${boardId}/`);
  return mapBoard(board);
}

export async function addBoard(name, studio, wifi = '') {
  const board = await apiRequest('/boards/', { method: 'POST', body: { name, studio, wifi } });
  return { ...mapBoard(board), token: board.token };
}

export async function updateBoardWifi(boardId, ssid) {
  const board = await apiRequest(`/boards/${boardId}/`, { method: 'PATCH', body: { wifi: ssid } });
  return mapBoard(board);
}

export async function removeBoard(boardId) {
  await apiRequest(`/boards/${boardId}/`, { method: 'DELETE' });
}

export async function resetBoardToken(boardId) {
  const board = await apiRequest(`/boards/${boardId}/token/`, { method: 'POST' });
  return { ...mapBoard(board), token: board.token };
}

export async function measureCalibrationStep(boardId, direction) {
  await delay(1600);
  const angles = { left: 12.4, right: 12.1, front: 34.8, back: 33.9 };
  return { direction, stopAngle: angles[direction] };
}

export async function saveCalibration(boardId) {
  await delay(600);
  return { boardId, calibratedAt: new Date().toISOString() };
}
