// Formatting helpers + tiny presentational atoms shared across views.

export function esc(value) {
  return String(value ?? '').replace(/[&<>"']/g, (c) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[c]));
}

/** WhatsApp-flavoured markdown → safe HTML (bold, italic, strike, code, line breaks). */
export function waHtml(text) {
  let h = esc(text);
  h = h.replace(/`([^`\n]+)`/g, '<code>$1</code>');
  h = h.replace(/(^|[^\w*])\*([^\s*](?:[^*\n]*[^\s*])?)\*(?=[^\w*]|$)/g, '$1<strong>$2</strong>');
  h = h.replace(/(^|[^\w_])_([^\s_](?:[^_\n]*[^\s_])?)_(?=[^\w_]|$)/g, '$1<em>$2</em>');
  h = h.replace(/~([^~\n]+)~/g, '<del>$1</del>');
  return h.replace(/\n/g, '<br>');
}

/** Plain text suitable for speech synthesis. */
export function plainText(text) {
  return String(text ?? '')
    .replace(/[`*_~#>|]/g, '')
    .replace(/₹\s?/g, ' rupees ')
    .replace(/·/g, ', ')
    .replace(/\p{Extended_Pictographic}|\uFE0F|\u200D/gu, '')
    .replace(/\s+/g, ' ')
    .trim();
}

export function WaText({ text, className = '' }) {
  return <span className={`wa-text ${className}`.trim()} dangerouslySetInnerHTML={{ __html: waHtml(text) }} />;
}

// ── Money ────────────────────────────────────────────────────────────────

export function money(paise, symbol = '₹') {
  const value = (Number(paise) || 0) / 100;
  const hasPaise = Math.round(Math.abs(value) * 100) % 100 !== 0;
  const formatted = new Intl.NumberFormat('en-IN', {
    minimumFractionDigits: hasPaise ? 2 : 0,
    maximumFractionDigits: 2,
  }).format(Math.abs(value));
  return `${value < 0 ? '−' : ''}${symbol}${formatted}`;
}

export function compactMoney(paise, symbol = '₹') {
  const value = (Number(paise) || 0) / 100;
  if (value >= 100000) {
    return symbol + new Intl.NumberFormat('en-IN', { notation: 'compact', maximumFractionDigits: 1 }).format(value);
  }
  if (value >= 1000) {
    return symbol + new Intl.NumberFormat('en-IN', { maximumFractionDigits: 1 }).format(Math.round(value / 100) / 10) + 'k';
  }
  return symbol + Math.round(value);
}

const CATEGORY_COLORS = {
  'Food': '#E8833A',
  'Groceries': '#159A55',
  'Transport': '#3B82C4',
  'Shopping': '#D65A9A',
  'Bills & Utilities': '#1F9E9E',
  'Rent': '#7B61C9',
  'Health': '#D14343',
  'Entertainment': '#A0673F',
  'Education': '#C99A1A',
  'Travel': '#2C8F9B',
  'Personal Care': '#B84AA6',
  'Gifts & Donations': '#6B8E23',
  'Other': '#8B96AB',
};

export function categoryColor(name) {
  return CATEGORY_COLORS[name] || '#8B96AB';
}

// ── Dates & times (always displayed in the user's timezone) ─────────────

const pad2 = (n) => String(n).padStart(2, '0');

export function tzDateKey(value, tz) {
  const d = value instanceof Date ? value : new Date(value || Date.now());
  if (Number.isNaN(d.getTime())) return '';
  return new Intl.DateTimeFormat('en-CA', {
    timeZone: tz || 'Asia/Kolkata', year: 'numeric', month: '2-digit', day: '2-digit',
  }).format(d);
}

export function todayKey(tz) {
  return tzDateKey(new Date(), tz);
}

export function shiftKey(key, days) {
  const d = new Date(`${key}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

export function keyToLabel(key, opts = {}) {
  if (!key) return '';
  const d = new Date(`${key}T12:00:00Z`);
  if (Number.isNaN(d.getTime())) return key;
  return new Intl.DateTimeFormat('en-IN', {
    timeZone: 'UTC', weekday: opts.weekday || undefined, day: 'numeric', month: 'short',
    year: opts.year ? 'numeric' : undefined,
  }).format(d);
}

export function chatDayLabel(iso, tz) {
  const key = tzDateKey(iso, tz);
  const today = todayKey(tz);
  if (key === today) return 'Today';
  if (key === shiftKey(today, -1)) return 'Yesterday';
  const sameYear = key.slice(0, 4) === today.slice(0, 4);
  return keyToLabel(key, { weekday: 'short', year: !sameYear });
}

export function clockTime(iso, tz) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  return new Intl.DateTimeFormat('en-IN', {
    timeZone: tz || 'Asia/Kolkata', hour: 'numeric', minute: '2-digit', hour12: true,
  }).format(d).toLowerCase().replace(/\s+/g, ' ');
}

export function ledgerDayLabel(key, tz) {
  const today = todayKey(tz);
  if (key === today) return `Today · ${keyToLabel(key, { weekday: 'short' })}`;
  if (key === shiftKey(today, -1)) return `Yesterday · ${keyToLabel(key, { weekday: 'short' })}`;
  return keyToLabel(key, { weekday: 'short', year: key.slice(0, 4) !== today.slice(0, 4) });
}

/** "YYYY-MM-DDTHH:MM" in the browser's local time → ISO UTC string (or null). */
export function localInputToIso(value) {
  if (!value) return null;
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? null : d.toISOString();
}

/** Current local time as a value for <input type="datetime-local">. */
export function nowLocalInput(offsetMinutes = 0) {
  const d = new Date(Date.now() + offsetMinutes * 60000);
  return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}T${pad2(d.getHours())}:${pad2(d.getMinutes())}`;
}

export function levelShort(level) {
  return { beginner: 'Beginner', intermediate: 'Intermediate', advanced: 'Advanced' }[level] || level || '';
}

/** Pretty-print WhatsApp digits for display: 918608853308 → +91 86088 53308. */
export function formatPhone(digits) {
  const d = String(digits || '').replace(/\D/g, '');
  if (!d) return '';
  if (d.length === 12 && d.startsWith('91')) return `+91 ${d.slice(2, 7)} ${d.slice(7)}`;
  if (d.length === 10) return `+91 ${d.slice(0, 5)} ${d.slice(5)}`;
  return `+${d}`;
}

export function humanize(value) {
  return String(value || '').replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
}

// ── Icons (inline SVG, currentColor) ─────────────────────────────────────

const PATHS = {
  check: '<path d="M5 12.6l4.2 4.2L19 7.2"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  trash: '<path d="M4 7h16M9.5 7V4.8h5V7M6.6 7l.8 12.1a1.6 1.6 0 0 0 1.6 1.5h6a1.6 1.6 0 0 0 1.6-1.5L17.4 7"/>',
  clock: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 1.8"/>',
  cal: '<rect x="4" y="5.5" width="16" height="14.5" rx="2.5"/><path d="M4 10h16M8.5 3.5v4M15.5 3.5v4"/>',
  send: '<path d="M4.5 11.6 19.8 4.6l-4.2 14.8-4-5.6-7.1-2.2Z"/><path d="M11.6 13.8 19.8 4.6"/>',
  mic: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3M8.8 21h6.4"/>',
  flame: '<path d="M12 21c-3.6 0-6.4-2.4-6.4-6 0-2.5 1.6-4.3 3-6 .3 1.4 1 2.4 2 3 .1-3.2 1.9-6.2 4.8-8-.2 2.6.6 4.6 2 6.4 1 1.3 1.6 2.8 1.6 4.6 0 3.6-2.9 6-7 6Z"/>',
  book: '<path d="M4.5 5.2c2.6-.8 5.2-.5 7.5.9 2.3-1.4 4.9-1.7 7.5-.9v13c-2.6-.8-5.2-.5-7.5.9-2.3-1.4-4.9-1.7-7.5-.9v-13Z"/><path d="M12 6.1v13"/>',
  settings: '<circle cx="12" cy="12" r="3.1"/><path d="M19.4 13.5a7.6 7.6 0 0 0 0-3l1.7-1.3-1.8-3.1-2 .8a7.7 7.7 0 0 0-2.6-1.5L14.3 3h-3.6l-.4 2.4a7.7 7.7 0 0 0-2.6 1.5l-2-.8-1.8 3.1 1.7 1.3a7.6 7.6 0 0 0 0 3l-1.7 1.3 1.8 3.1 2-.8a7.7 7.7 0 0 0 2.6 1.5l.4 2.4h3.6l.4-2.4a7.7 7.7 0 0 0 2.6-1.5l2 .8 1.8-3.1-1.7-1.3Z"/>',
  close: '<path d="M6 6l12 12M18 6 6 18"/>',
  refresh: '<path d="M19.5 12a7.5 7.5 0 1 1-2.2-5.3"/><path d="M19.8 4.5v4.2h-4.2"/>',
  logout: '<path d="M13.8 4.5h3.4a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2h-3.4"/><path d="M9.6 8.2 5.8 12l3.8 3.8M6.2 12h8.6"/>',
  pause: '<path d="M9 5v14M15 5v14"/>',
  play: '<path d="M7.5 5.2v13.6L19 12 7.5 5.2Z"/>',
  bulb: '<path d="M9 18h6M10 21h4M12 3a6 6 0 0 0-3.6 10.8c.6.5.9 1.2.9 2V16h5.4v-.2c0-.8.3-1.5.9-2A6 6 0 0 0 12 3Z"/>',
  phone: '<path d="M6.6 3.8h3l1.4 4-2 1.5a12 12 0 0 0 5.7 5.7l1.5-2 4 1.4v3a1.8 1.8 0 0 1-2 1.8C10.9 18.7 5.3 13.1 4.8 5.8a1.8 1.8 0 0 1 1.8-2Z"/>',
  wallet: '<path d="M4 7.5A2.5 2.5 0 0 1 6.5 5h10A2.5 2.5 0 0 1 19 7.5v9a2.5 2.5 0 0 1-2.5 2.5h-10A2.5 2.5 0 0 1 4 16.5v-9Z"/><path d="M4 9h15M15.5 13h.01"/><circle cx="15.6" cy="13.2" r="1"/>',
  undo: '<path d="M4.5 9.5h9.2a5.3 5.3 0 0 1 0 10.6H8"/><path d="M8.5 5 4.5 9.5 8.5 14"/>',
  arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
  search: '<circle cx="11" cy="11" r="6.5"/><path d="m16 16 4.5 4.5"/>',
};

export function Icon({ name, size = 18, className = '', strokeWidth = 1.9, ...rest }) {
  return (
    <svg
      viewBox="0 0 24 24" width={size} height={size} fill="none" stroke="currentColor"
      strokeWidth={strokeWidth} strokeLinecap="round" strokeLinejoin="round"
      className={className} aria-hidden="true" {...rest}
      dangerouslySetInnerHTML={{ __html: PATHS[name] || '' }}
    />
  );
}

export function BrandMark({ className = 'brand-mark' }) {
  return (
    <svg className={className} viewBox="0 0 40 40" aria-hidden="true">
      <circle cx="20" cy="20" r="20" fill="#16233F" />
      <path d="M20 8 L27.2 23.5 C27.2 29 24 32.4 20 32.4 C16 32.4 12.8 29 12.8 23.5 Z" fill="#FFD65A" />
      <circle cx="20" cy="23" r="2.6" fill="#16233F" />
      <path d="M20 25.4 V32.4" stroke="#16233F" strokeWidth="2" strokeLinecap="round" />
    </svg>
  );
}
