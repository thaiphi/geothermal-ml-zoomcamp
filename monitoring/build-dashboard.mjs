// Generate a Grafana development replay dashboard from saved, pre-reserve predictions.
import assert from 'node:assert/strict';
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';

const root = new URL('../', import.meta.url);
const cutoff = '2025-08-04';
const dayMs = 86_400_000;
const source = name => JSON.parse(readFileSync(new URL(name, root), 'utf8'));
const offset = (iso, days) => new Date(Date.parse(iso) + days * dayMs).toISOString().slice(0, 10);
const sunday = source('WEEKLY_NONLINEAR_DEVELOPMENT.json');
const saturday = source('WEEKLY_SATURDAY_DEVELOPMENT.json');
for (const dataset of [saturday, sunday]) {
  assert.equal(dataset.cutoff_exclusive, cutoff);
  assert.equal(new Set(dataset.predictions.map(row => row.origin)).size, dataset.predictions.length);
  for (const row of dataset.predictions) {
    assert.match(row.origin, /^\d{4}-\d{2}-\d{2}$/);
    assert.ok(offset(row.origin, 7) < cutoff, 'Forecast horizon touches the reserve');
  }
}
const byOrigin = new Map(saturday.predictions.map(row => [row.origin, row]));
const pairs = sunday.predictions.flatMap(row => byOrigin.has(row.origin) ? [[row, byOrigin.get(row.origin)]] : []);
assert.equal(pairs.length, 271);
const series = [
  { label: 'Sunday persistence', index: 0, key: 'persistence' },
  { label: 'Saturday persistence', index: 1, key: 'persistence' },
  { label: 'Sunday neural comparison', index: 0, key: 'mlp_raw' },
];
for (const pair of pairs) {
  assert.equal(pair[1].input_date, offset(pair[0].origin, -1));
  assert.deepEqual(pair[0].actual, pair[1].actual);
  for (const vector of [pair[0].actual, ...series.map(({index, key}) => pair[index][key])]) {
    assert.equal(vector.length, 7);
    assert.ok(vector.every(Number.isFinite));
  }
}

function csv(headers, rows) {
  const encode = v => '"' + String(v).replaceAll('"', '""') + '"';
  return [headers, ...rows].map(row => row.map(encode).join(',')).join('\n');
}

const last = pairs.at(-1);
const latest = last[0].origin;
const label = names => names.map(item => item.label);
const round = value => Number(value.toFixed(3));
const leadErrors = [];
const recentForecast = [];
const errorsByWeek = pairs.map(pair => [
  pair[0].origin + 'T00:00:00Z',
  ...series.map(({index, key}) => round(pair[index][key].reduce(
    (sum, x, lead) => sum + Math.abs(x - pair[0].actual[lead]), 0) / 7)),
]);
for (let lead = 0; lead < 7; lead++) {
  leadErrors.push([
    'Day ' + (lead + 1),
    ...series.map(({index, key}) => round(pairs.reduce(
      (sum, pair) => sum + Math.abs(pair[index][key][lead] - pair[0].actual[lead]), 0) / pairs.length)),
  ]);
  recentForecast.push([
    offset(latest, lead + 1),
    round(last[0].actual[lead]),
    ...series.map(({index, key}) => round(last[index][key][lead])),
  ]);
}

const datasource = { type: 'grafana-testdata-datasource', uid: 'lightning-dock-replay' };
function panel(id, title, type, gridPos, description, csvContent, options = {}) {
  return {
    id, title, type, gridPos, description, datasource, options,
    targets: [{ refId: 'A', scenarioId: 'csv_content', csvContent, datasource }],
    fieldConfig: { defaults: { decimals: 0, unit: 'suffix: kW' }, overrides: [] },
  };
}
const definition = {
  id: null,
  uid: 'lightning-dock-development',
  title: 'Lightning Dock forecast monitoring',
  description: 'Replay of saved development forecasts and observed export. Rolling weekday persistence is available in the API.',
  schemaVersion: 41,
  version: 1,
  editable: false,
  tags: ['lightning-dock', 'development replay'],
  timezone: 'utc',
  time: { from: pairs[0][0].origin + 'T00:00:00Z', to: offset(latest, 7) + 'T23:59:59Z' },
  timepicker: { hidden: true },
  panels: [
    {
      id: 1, type: 'text', title: 'Development replay',
      gridPos: { x: 0, y: 0, w: 24, h: 4 },
      options: { mode: 'markdown', content:
        '**271 matched development weeks.** The Saturday and Sunday labels identify the last report date available to forecasts for the same Monday–Sunday targets. The Sunday neural comparison uses saved validation predictions. The dashboard displays historical results. It has no source receipt timestamps or live service telemetry. Reserve scoring is paused.' },
    },
    panel(2, 'Forecast error by lead day', 'barchart', { x: 0, y: 4, w: 12, h: 11 },
      'Mean absolute error in kW on identical target dates and issue weeks.',
      csv(['Lead', ...label(series)], leadErrors),
      { xField: 'Lead', orientation: 'vertical', legend: { displayMode: 'list', placement: 'bottom' } }),
    panel(3, 'Latest archived outlook and actuals', 'table', { x: 12, y: 4, w: 12, h: 11 },
      'Nominal issue ' + latest + '. Persistence used reports dated ' + latest + ' and ' + last[1].input_date + '.',
      csv(['Target date', 'Actual export', ...label(series)], recentForecast),
      { showHeader: true, cellHeight: 'sm' }),
    panel(4, 'Weekly forecast error over time', 'timeseries', { x: 0, y: 15, w: 24, h: 10 },
      'One point per matched forecast week. Errors are averaged across seven leads. Report arrival timing remains unverified.',
      csv(['Time', ...label(series)], errorsByWeek),
      { legend: { displayMode: 'list', placement: 'bottom' }, tooltip: { mode: 'multi' } }),
  ],
};

const folder = new URL('dashboards/', import.meta.url);
mkdirSync(folder, { recursive: true });
writeFileSync(new URL('development-replay.json', folder), JSON.stringify(definition, null, 2) + '\n');
console.log('Generated dashboard for', pairs.length, 'matched development weeks, latest issue', latest);
