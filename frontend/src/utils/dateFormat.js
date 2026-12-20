const MONTHS_PT = [
  'JAN',
  'FEV',
  'MAR',
  'ABR',
  'MAI',
  'JUN',
  'JUL',
  'AGO',
  'SET',
  'OUT',
  'NOV',
  'DEZ',
];

function pad2(n) {
  return String(n).padStart(2, '0');
}

export function formatDateParts(day, month1to12, year) {
  const mIdx = Number(month1to12) - 1;
  if (mIdx < 0 || mIdx > 11) return `${pad2(day)}-${pad2(month1to12)}-${year}`;
  return `${pad2(day)}-${MONTHS_PT[mIdx]}-${year}`;
}

export function formatDateObj(date) {
  if (!(date instanceof Date) || Number.isNaN(date.getTime())) return '';
  return formatDateParts(date.getDate(), date.getMonth() + 1, date.getFullYear());
}

/**
 * Formats any Date, ISO date ("2026-12-19"), ISO timestamp, "DD/MM/YYYY",
 * or mixed text ("2026-12-20 às 14:30") into DD-MMM-AAAA (e.g. "19-DEZ-2026").
 */
export function formatDateDMY(value) {
  if (!value) return '';
  if (value instanceof Date) return formatDateObj(value);

  const raw = String(value).trim();
  if (!raw) return '';

  // Exact YYYY-MM-DD (avoid UTC timezone shift)
  const isoDateOnly = raw.match(/^(\d{4})-(\d{2})-(\d{2})$/);
  if (isoDateOnly) {
    return formatDateParts(isoDateOnly[3], isoDateOnly[2], isoDateOnly[1]);
  }

  // Exact ISO timestamp with T (e.g., 2026-12-19T22:53:00-03:00)
  if (/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(raw)) {
    const parsed = new Date(raw);
    if (!Number.isNaN(parsed.getTime())) {
      return formatDateObj(parsed);
    }
  }

  // Exact DD/MM/YYYY or DD-MM-YYYY
  const brDateOnly = raw.match(/^(\d{1,2})[/-](\d{1,2})[/-](\d{4})$/);
  if (brDateOnly) {
    return formatDateParts(brDateOnly[1], brDateOnly[2], brDateOnly[3]);
  }

  // Mixed strings (e.g., reminders: "2026-12-20 às 15:00" or "20/12/2026 15:00")
  let formatted = raw.replace(/\b(\d{4})-(\d{2})-(\d{2})\b/g, (_, y, m, d) =>
    formatDateParts(d, m, y)
  );
  formatted = formatted.replace(/\b(\d{1,2})\/(\d{1,2})\/(\d{4})\b/g, (_, d, m, y) =>
    formatDateParts(d, m, y)
  );
  return formatted;
}

/**
 * Formats a Date with PT-BR weekday + DD-MMM-AAAA (e.g., "Sábado, 19-DEZ-2026").
 */
export function formatDateWithWeekday(date) {
  if (!(date instanceof Date) || Number.isNaN(date.getTime())) return '';
  const weekday = date.toLocaleDateString('pt-BR', { weekday: 'long' });
  const capitalized = weekday.charAt(0).toUpperCase() + weekday.slice(1);
  return `${capitalized}, ${formatDateObj(date)}`;
}

/**
 * Formats an ISO timestamp for logs: { time: "22:53:03", date: "19-DEZ-2026" }.
 */
export function formatLogDateTime(isoStr) {
  if (!isoStr) return { time: '--:--:--', date: '' };
  try {
    const d = new Date(isoStr);
    if (Number.isNaN(d.getTime())) {
      return { time: isoStr.slice(11, 19), date: formatDateDMY(isoStr.slice(0, 10)) };
    }
    const time = d.toLocaleTimeString('pt-BR', { hour12: false });
    const date = formatDateObj(d);
    return { time, date };
  } catch {
    return { time: isoStr.slice(11, 19), date: formatDateDMY(isoStr.slice(0, 10)) };
  }
}
