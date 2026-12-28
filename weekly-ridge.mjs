import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const start = performance.now();
const exportSaturday = process.argv[2] === '--export-saturday-plant-development' && process.argv.length === 3;
const exportPlant = exportSaturday || (process.argv[2] === '--export-plant-development' && process.argv.length === 3);
const exportDaily = process.argv[2] === '--export-daily-development' && process.argv.length === 3;
const plantOnly = exportDaily || exportPlant || process.argv[2] === '--plant-only';
const alpha = plantOnly && !exportPlant ? Number(process.argv[3]) : 1;
if (!exportDaily && !exportPlant && process.argv.length > 2 && (!plantOnly || process.argv.length !== 4 || !Number.isFinite(alpha) || alpha <= 0)) {
  throw new Error('Use --plant-only with a positive Ridge alpha');
}
const dayMs = 86400000;
const reserve = '2025-08-04';
const archive = fileURLToPath(new URL('./data/raw/04_PRODUCTION_INJECTION_GENERATION.zip', import.meta.url));
const csv = execFileSync('tar', ['-xOf', archive, 'production_injection_generation_reports_daily.csv'], { encoding: 'utf8', maxBuffer: 8 * 1024 * 1024 });
const cellPattern = /(?:"((?:[^"]|"")*)"|([^",\r\n]*))(,|\r?\n|$)/gy;
let row = [], headers;
const reports = new Map();
while (cellPattern.lastIndex < csv.length) {
  const match = cellPattern.exec(csv);
  if (!match) throw new Error('Invalid CSV');
  row.push(match[1] === undefined ? match[2] : match[1].replaceAll('""', '"'));
  if (match[3] === ',') continue;
  if (!headers) {
    headers = row;
    if (headers[0] !== 'date' || headers[1] !== 'error') throw new Error('Unexpected schema');
  } else {
    const [date, error, ...cells] = row;
    if (row.length !== headers.length) throw new Error('Unexpected row width');
    if (!error && /^\d{4}-\d{2}-\d{2}$/.test(date) && date < reserve) {
      const day = Date.parse(date);
      if (Number.isFinite(day) && new Date(day).toISOString().slice(0, 10) === date) {
        const values = cells.map(v => v.trim() === '' ? null : Number(v));
        if (values.some(v => v !== null && !Number.isFinite(v))) throw new Error('Nonfinite source measurement');
        if (!reports.has(day)) reports.set(day, []);
        reports.get(day).push(values);
      }
    }
  }
  row = [];
}
if (row.length) throw new Error('Incomplete CSV');

const net = 'net_to_grid_kw';
const thermal = ['geo_supply_temp_f', 'geo_exit_temp_f', 'geo_exit_flow_gpm'];
const columns = [net, ...thermal, 'ambient_temp_f'];
if (!plantOnly) columns.push(...headers.filter(h => /^well::.+::(?:flow|hrs)$/.test(h)));
const indices = columns.map(h => headers.indexOf(h) - 2);
if (indices.some(i => i < 0)) throw new Error('Missing feature column');
const daily = new Map();
for (const [day, source] of reports) {
  const values = indices.map(i => {
    const unique = [...new Set(source.map(r => r[i]).filter(v => v !== null))];
    return unique.length === 1 ? unique[0] : null;
  });
  const [power, inlet, outlet, rate] = values;
  if (power !== null && (power < 0 || power > 20000)) values[0] = null;
  const drop = inlet - outlet;
  const validHeat = [inlet, outlet, rate].every(v => v !== null)
    && inlet >= 40 && inlet <= 500 && outlet >= 40 && outlet <= 500
    && drop > 0 && drop < 200 && rate > 0 && rate < 10000
    && source.some(r => thermal.every((_, i) => r[indices[i + 1]] === values[i + 1]));
  for (let i = 0; i < columns.length; i++) {
    if ((columns[i].endsWith('::flow') && values[i] < 0)
        || (columns[i].endsWith('::hrs') && (values[i] < 0 || values[i] > 24))) values[i] = null;
  }
  daily.set(day, { values, heat: validHeat ? rate * drop : null });
}

if (exportDaily) {
  const readings = [...daily.keys()].sort((a, b) => a - b)
    .filter(day => daily.get(day).values[0] !== null)
    .map(day => [new Date(day).toISOString().slice(0, 10), daily.get(day).values[0]]);
  await new Promise(resolve => process.stdout.write(JSON.stringify({ reserve, readings }), resolve));
  process.exit(0);
}

const lags = [0, 1, 6];
const powerAt = d => daily.get(d)?.values[0] ?? null;
const weeks = [];
for (const inputDay of [...daily.keys()].sort((a, b) => a - b)) {
  if (new Date(inputDay).getUTCDay() !== (exportSaturday ? 6 : 0) || powerAt(inputDay) === null) continue;
  const day = inputDay + (exportSaturday ? dayMs : 0);
  const y = Array.from({ length: 7 }, (_, i) => powerAt(day + (i + 1) * dayMs));
  if (y.includes(null)) continue;
  const history = Array.from({ length: 7 }, (_, i) => powerAt(inputDay + (i - 6) * dayMs));
  const raw = [], heat = [];
  for (const lag of lags) {
    const snapshot = daily.get(inputDay - lag * dayMs);
    const input = snapshot?.values ?? columns.map(() => null);
    const proxy = snapshot?.heat ?? null;
    raw.push(...input, ...input.map(v => Number(v === null)), Number(proxy === null));
    heat.push(proxy);
  }
  weeks.push({ day, y, history, raw, augmented: [...raw, ...heat], originHeat: heat[0] !== null, heat });
}
if (!exportSaturday && (weeks.length !== 429 || weeks.filter(w => !w.history.includes(null)).length !== 409)) throw new Error('Unexpected development cohort');

if (exportPlant) {
  const payload = JSON.stringify({
    reserve, columns, lags, weeks,
    ...(exportSaturday ? {
      inputDayOffset: -1,
      developmentManifestSha256: createHash('sha256').update(JSON.stringify(weeks)).digest('hex'),
    } : {
      archiveSha256: createHash('sha256').update(readFileSync(archive)).digest('hex'),
    }),
  });
  await new Promise(resolve => process.stdout.write(payload + '\n', resolve));
  process.exit(0);
}

function median(values) {
  values.sort((a, b) => a - b);
  const i = Math.floor(values.length / 2);
  return values.length % 2 ? values[i] : (values[i - 1] + values[i]) / 2;
}

let fitCount = 0;
function ridge(train, arm) {
  fitCount++;
  const columns = [];
  for (let i = 0; i < train[0][arm].length; i++) {
    const observed = train.map(w => w[arm][i]).filter(v => v !== null);
    if (!observed.length) continue;
    const fill = median(observed);
    const values = train.map(w => w[arm][i] ?? fill);
    const mean = values.reduce((sum, x) => sum + x, 0) / values.length;
    const scale = Math.sqrt(values.reduce((sum, x) => sum + (x - mean) ** 2, 0) / values.length);
    if (scale > 1e-10) columns.push({ i, fill, mean, scale });
  }
  const transform = row => columns.map(({ i, fill, mean, scale }) => ((row[i] ?? fill) - mean) / scale);
  const x = train.map(w => transform(w[arm]));
  const yMean = Array.from({ length: 7 }, (_, i) => train.reduce((sum, w) => sum + w.y[i], 0) / train.length);
  const p = columns.length;
  const gram = Array.from({ length: p }, () => new Float64Array(p));
  const rhs = Array.from({ length: 7 }, () => new Float64Array(p));
  for (let r = 0; r < train.length; r++) {
    for (let i = 0; i < p; i++) {
      for (let j = 0; j <= i; j++) gram[i][j] += x[r][i] * x[r][j];
      for (let k = 0; k < 7; k++) rhs[k][i] += x[r][i] * (train[r].y[k] - yMean[k]);
    }
  }
  const lower = Array.from({ length: p }, () => new Float64Array(p));
  for (let i = 0; i < p; i++) {
    for (let j = 0; j <= i; j++) {
      let value = gram[i][j] + (i === j ? alpha : 0);
      for (let k = 0; k < j; k++) value -= lower[i][k] * lower[j][k];
      lower[i][j] = i === j ? Math.sqrt(value) : value / lower[j][j];
      if (!Number.isFinite(lower[i][j]) || (i === j && lower[i][j] <= 0)) throw new Error('Invalid Ridge factor');
    }
  }
  const weights = rhs.map(b => {
    const u = new Float64Array(p), w = new Float64Array(p);
    for (let i = 0; i < p; i++) {
      let value = b[i];
      for (let j = 0; j < i; j++) value -= lower[i][j] * u[j];
      u[i] = value / lower[i][i];
    }
    for (let i = p - 1; i >= 0; i--) {
      let value = u[i];
      for (let j = i + 1; j < p; j++) value -= lower[j][i] * w[j];
      w[i] = value / lower[i][i];
    }
    for (let i = 0; i < p; i++) {
      let residual = alpha * w[i] - b[i];
      for (let j = 0; j < p; j++) residual += gram[Math.max(i, j)][Math.min(i, j)] * w[j];
      if (Math.abs(residual) > 1e-7 * Math.max(1, Math.abs(b[i]))) throw new Error('Ridge solve check failed');
    }
    return w;
  });
  return row => {
    const input = transform(row[arm]);
    return weights.map((w, k) => w.reduce((sum, value, i) => sum + value * input[i], yMean[k]));
  };
}

const expected = [[150,42,39],[192,48,44],[240,49,49],[290,49,48],[340,41,36],[382,46,45]];
const argmin = xs => xs.indexOf(Math.min(...xs));
const arms = ['persistence', 'raw', 'augmented'];
function summarize(rows) {
  const result = {};
  for (const arm of arms) {
    const perLead = Array.from({ length: 7 }, (_, k) => rows.reduce((sum, r) => sum + Math.abs(r[arm][k] - r.actual[k]), 0) / rows.length);
    result[arm] = { mae: perLead.reduce((sum, x) => sum + x, 0) / 7, perLead };
  }
  const matched = rows.filter(r => r.lastWeekDay !== null);
  for (const arm of ['lastWeekDay', 'raw', 'augmented']) {
    const gaps = matched.map(r => r.actual[arm === 'lastWeekDay' ? r.lastWeekDay : argmin(r[arm])] - Math.min(...r.actual));
    result[arm] = { ...result[arm], gap: gaps.reduce((a, b) => a + b, 0) / gaps.length, hits: gaps.filter(v => v === 0).length };
  }
  if (plantOnly) {
    const coverage = lags.map((lag, lagIndex) => ({
      lag,
      observed: Object.fromEntries(columns.map((name, i) => [name,
        rows.filter(r => r.available[lagIndex][i]).length])),
      heatObserved: rows.filter(r => r.available[lagIndex][columns.length]).length,
    }));
    const errors = (r, arm) => r[arm].reduce((sum, v, i) => sum + Math.abs(v - r.actual[i]), 0) / 7;
    const weeklyDeltas = rows.map(r => errors(r, 'augmented') - errors(r, 'raw'));
    const lastWeekAbsoluteError = matched.reduce((sum, r) => sum + errors(r, 'lastWeek'), 0);
    result.lastWeek = { weeks: matched.length, mae: lastWeekAbsoluteError / matched.length };
    result.coverage = coverage;
    result.paired = {
      augmentedMinusRawMae: result.augmented.mae - result.raw.mae,
      augmentedMinusRawGap: result.augmented.gap - result.raw.gap,
      augmentedWeekWins: weeklyDeltas.filter(delta => delta < -1e-9).length,
      rawWeekWins: weeklyDeltas.filter(delta => delta > 1e-9).length,
    };
    for (const arm of arms) {
      const forecast = rows.flatMap(r => r[arm]);
      result[arm].extremes = {
        belowZero: forecast.filter(v => v < 0).length,
        above20000: forecast.filter(v => v > 20000).length,
        min: Math.min(...forecast), max: Math.max(...forecast),
      };
    }
  }
  return { weeks: rows.length, matched: matched.length, ...result };
}

const folds = [];
const predictions = [];
for (let year = 2019; year <= 2024; year++) {
  const first = Date.parse(year + '-08-04');
  const next = Date.parse((year + 1) + '-08-04');
  const train = weeks.filter(w => w.day + 7 * dayMs < first);
  const validation = weeks.filter(w => w.day >= first && w.day + 7 * dayMs < next);
  const counts = [train.length, validation.length, validation.filter(w => !w.history.includes(null)).length];
  if (counts.some((x, i) => x !== expected[year - 2019][i])) throw new Error('Fold count mismatch');
  const raw = ridge(train, 'raw'), augmented = ridge(train, 'augmented');
  const rows = validation.map(w => ({
    origin: new Date(w.day).toISOString().slice(0, 10), actual: w.y,
    persistence: Array(7).fill(w.history[6]), raw: raw(w), augmented: augmented(w),
    lastWeekDay: w.history.includes(null) ? null : argmin(w.history), originHeat: w.originHeat,
    ...(plantOnly && {
      lastWeek: w.history.includes(null) ? null : w.history,
      available: lags.map((lag, i) => [
        ...w.raw.slice(i * (2 * columns.length + 1), i * (2 * columns.length + 1) + columns.length)
          .map(v => v !== null),
        w.heat[i] !== null,
      ]),
    }),
  }));
  if (rows.some(r => arms.some(a => r[a].some(v => !Number.isFinite(v))))) throw new Error('Nonfinite prediction');
  folds.push({ year, train: train.length, ...summarize(rows) });
  predictions.push(...rows);
}
if (fitCount !== 12 || predictions.length !== 275 || new Set(predictions.map(r => r.origin)).size !== 275) throw new Error('Run manifest mismatch');
const output = {
  runtime: process.version,
  ...(plantOnly ? {
    developmentManifestSha256: createHash('sha256').update(JSON.stringify(weeks)).digest('hex'),
    configuration: {
      scope: 'plant-only', preprocessing: 'training-fold median imputation and standardization',
      missingness: 'raw and heat availability masks in both arms',
      interaction: 'exit flow times supply-minus-exit temperature where screened inputs share a report',
      inputSupport: 'all eligible validation weeks', exploratory: alpha !== 1,
    },
    foldWins: {
      augmented: folds.filter(f => f.paired.augmentedMinusRawMae < -1e-9).length,
      raw: folds.filter(f => f.paired.augmentedMinusRawMae > 1e-9).length,
    },
  } : { archiveSha256: createHash('sha256').update(readFileSync(archive)).digest('hex') }),
  developmentCutoffExclusive: reserve, fitCount, alpha, lags, columns, folds,
  pooled: summarize(predictions), originHeatSubset: summarize(predictions.filter(r => r.originHeat)),
  elapsedMs: Math.round(performance.now() - start), peakRssKiB: process.resourceUsage().maxRSS, predictions,
};
console.log(JSON.stringify(output, null, 2));
