export function formatExpiry(iso) {
  return new Date(iso).toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' });
}

export function initialsFromName(name) {
  return (name || '').split(' ').map((part) => part[0]).join('').slice(0, 2).toUpperCase();
}

export function formatTime(iso) {
  if (!iso) return '--:--';
  return new Date(iso).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' });
}

export function formatShortDate(iso) {
  if (!iso) return null;
  return new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' });
}

export function dateBadge(iso) {
  if (!iso) return { month: '--', day: '--' };
  const date = new Date(iso);
  return {
    month: date.toLocaleDateString('en-GB', { month: 'short' }).toUpperCase(),
    day: date.toLocaleDateString('en-GB', { day: '2-digit' }),
  };
}

export function formatElapsed(ms) {
  const totalSeconds = Math.floor(ms / 1000);
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  return `${minutes}:${String(seconds).padStart(2, '0')}`;
}

export function formatSwayNow(x, y) {
  const xLabel = `${Math.abs(x).toFixed(0)} mm ${x >= 0 ? 'right' : 'left'}`;
  const yLabel = `${Math.abs(y).toFixed(0)} mm ${y >= 0 ? 'front' : 'back'}`;
  return `${xLabel} · ${yLabel}`;
}
