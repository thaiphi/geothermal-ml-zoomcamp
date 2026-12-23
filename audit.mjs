import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const archive = fileURLToPath(new URL('./data/raw/04_PRODUCTION_INJECTION_GENERATION.zip', import.meta.url));
const csv = execFileSync('tar', ['-xOf', archive, 'production_injection_generation_reports_daily.csv'], {
  encoding: 'utf8',
  maxBuffer: 8 * 1024 * 1024,
});
const fields = /(?:"((?:[^"]|"")*)"|([^",\r\n]*))(,|\r?\n|$)/gy;
const records = [];
let record = [];
while (fields.lastIndex < csv.length) {
  const match = fields.exec(csv);
  if (!match) throw new Error(`Invalid CSV after ${records.length} records`);
  record.push(match[1] === undefined ? match[2] : match[1].replaceAll('""', '"'));
  if (match[3] === ',') continue;
  records.push(record);
  record = [];
}
if (record.length) throw new Error('Incomplete final CSV row');

const [headers, ...rows] = records;
if (headers[0] !== 'date' || headers[1] !== 'error' || rows.some((row) => row.length !== headers.length)) {
  throw new Error('Unexpected input shape');
}
const wells = new Set(headers.filter((header) => header.startsWith('well::')).map((header) => header.split('::')[1]));
const netColumn = headers.indexOf('net_to_grid_kw') - 2;
if (netColumn < 0) throw new Error('Missing net_to_grid_kw');

const dayMs = 24 * 60 * 60 * 1000;
const reserveStart = Date.parse('2025-08-04');
const byDay = new Map();
let validReports = 0;
for (const [date, error, ...cells] of rows) {
  if (error || !/^\d{4}-\d{2}-\d{2}$/.test(date)) continue;
  const day = Date.parse(date);
  if (!Number.isFinite(day) || new Date(day).toISOString().slice(0, 10) !== date) continue;
  const values = cells.map((cell) => cell.trim() === '' ? null : Number(cell));
  if (values.some((value) => value !== null && !Number.isFinite(value))) {
    throw new Error('Non-numeric measurement in a valid daily report');
  }
  if (!byDay.has(day)) byDay.set(day, []);
  byDay.get(day).push(values);
  validReports++;
}

let multipleReportDates = 0;
let differingMeasurementDates = 0;
let netConflictDates = 0;
const screenedNetDates = new Set();
const strictNetDates = new Set();
for (const [day, reports] of byDay) {
  const distinct = reports[0].map((_, column) => new Set(
    reports.map((report) => report[column]).filter((value) => value !== null),
  ));
  if (reports.length > 1) multipleReportDates++;
  if (distinct.some((values) => values.size > 1)) differingMeasurementDates++;
  const net = distinct[netColumn];
  if (net.size > 1) netConflictDates++;
  if (net.size !== 1) continue;
  const [kw] = net;
  if (kw < 0 || kw > 20_000) continue;
  screenedNetDates.add(day);
  if (reports.length === 1) strictNetDates.add(day);
}

function pairCoverage(dates, horizonDays) {
  const counts = { development: 0, reserve: 0, crossesBoundary: 0 };
  for (const originDay of dates) {
    const targetDay = originDay + horizonDays * dayMs;
    if (!dates.has(targetDay)) continue;
    if (targetDay < reserveStart) counts.development++;
    else if (originDay >= reserveStart) counts.reserve++;
    else counts.crossesBoundary++;
  }
  return counts;
}

console.log(JSON.stringify({
  rawRows: rows.length,
  columns: headers.length,
  wells: wells.size,
  validReports,
  validDates: byDay.size,
  multipleReportDates,
  differingMeasurementDates,
  netConflictDates,
  screenedNetDates: screenedNetDates.size,
  nextDay: pairCoverage(screenedNetDates, 1),
  sevenDay: pairCoverage(screenedNetDates, 7),
  strictNextDay: pairCoverage(strictNetDates, 1),
}, null, 2));
