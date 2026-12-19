/** Paired scenario simulation. All parameters are assumptions in seconds, laps, or fractions. */
export const strategyVersion = 'paired-strategy-v1';
export const compounds = ['SOFT', 'MEDIUM', 'HARD'];
export const assumptionFields = {
  horizon: {label:'Laps remaining', min:5, max:80, step:1, initial:28},
  startingAge: {label:'Starting tyre age (laps)', min:0, max:60, step:1, initial:12},
  greenPitLoss: {label:'Green-flag pit loss (s)', min:0, max:60, step:.5, initial:22},
  pitVariation: {label:'Pit loss standard deviation (s)', min:0, max:8, step:.1, initial:1.2},
  rejoinChance: {label:'Green-flag rejoin traffic chance', min:0, max:1, step:.05, initial:.35},
  rejoinPenalty: {label:'Traffic cost per affected lap (s)', min:0, max:10, step:.1, initial:1.1},
  warmUpCost: {label:'Warm-up loss on first green lap (s)', min:0, max:8, step:.1, initial:.5},
  neutralChance: {label:'Neutralisation start chance per green lap', min:0, max:1, step:.01, initial:.035},
  neutralStay: {label:'Chance neutralisation continues next lap', min:0, max:1, step:.05, initial:.65},
  neutralPitFraction: {label:'Neutralised pit loss fraction', min:0, max:1, step:.05, initial:.55},
  neutralTyreFraction: {label:'Neutralised tyre pace difference fraction', min:0, max:1, step:.05, initial:.4},
  degVariation: {label:'Degradation multiplier standard deviation', min:0, max:1, step:.05, initial:.23},
  sensitivity: {label:'Pit loss sensitivity half-width (s)', min:0, max:15, step:.5, initial:4},
  seed: {label:'Simulation seed', min:0, max:4294967295, step:1, initial:2718},
  draws: {label:'Number of paired trials', min:128, max:4096, step:1, initial:1024},
};

const defaultTyres = {
  SOFT:{offset:-.5, slope:.14},
  MEDIUM:{offset:0, slope:.09},
  HARD:{offset:.37, slope:.045},
};

export function initialComparison() {
  return {
    ...Object.fromEntries(Object.entries(assumptionFields).map(([key, field]) => [key, field.initial])),
    startingCompound:'MEDIUM',
    tyres:Object.fromEntries(compounds.map(compound => [compound, {...defaultTyres[compound]}])),
    plans:[
      {id:'A', label:'One stop', stops:[{lap:12, compound:'HARD'}]},
      {id:'B', label:'Earlier stop', stops:[{lap:6, compound:'HARD'}]},
      {id:'C', label:'Two stops', stops:[{lap:4, compound:'SOFT'}, {lap:16, compound:'MEDIUM'}]},
    ],
  };
}

function readNumber(value, field) {
  const number = typeof value === 'string' && value.trim() ? Number(value) : value;
  if (!Number.isFinite(number) || number < field.min || number > field.max
    || (field.step === 1 && !Number.isInteger(number))) {
    throw new RangeError(`${field.label} must be between ${field.min} and ${field.max}${field.step===1?' and use a whole number':''}.`);
  }
  return number;
}

export function normalizeComparison(input) {
  if (!input || typeof input !== 'object') throw new RangeError('Provide a scenario comparison.');
  const normalized = {};
  for (const [key, field] of Object.entries(assumptionFields)) normalized[key] = readNumber(input[key], field);
  if (!compounds.includes(input.startingCompound)) throw new RangeError('Choose a valid starting compound.');
  normalized.startingCompound = input.startingCompound;
  normalized.tyres = {};
  for (const compound of compounds) {
    normalized.tyres[compound] = {
      offset:readNumber(input.tyres?.[compound]?.offset, {label:`${compound} pace offset`, min:-5, max:5}),
      slope:readNumber(input.tyres?.[compound]?.slope, {label:`${compound} degradation`, min:0, max:2}),
    };
  }
  if (!Array.isArray(input.plans) || input.plans.length !== 3) throw new RangeError('Provide schedules for all three strategies.');
  normalized.plans = input.plans.map((plan, index) => {
    const id = 'ABC'[index];
    const label = typeof plan?.label === 'string' && plan.label.trim() ? plan.label.trim().slice(0,32) : `Strategy ${id}`;
    if (!Array.isArray(plan?.stops) || plan.stops.length > 3) throw new RangeError(`${id} supports up to three stops.`);
    let previous = 0;
    const stops = plan.stops.map(stop => {
      const lap = readNumber(stop?.lap, {label:`Strategy ${id} pit lap`, min:1, max:normalized.horizon, step:1});
      if (lap <= previous) throw new RangeError(`Strategy ${id} needs distinct pit laps in increasing order.`);
      if (!compounds.includes(stop?.compound)) throw new RangeError(`Strategy ${id} needs a valid stop compound.`);
      previous = lap;
      return {lap, compound:stop.compound};
    });
    return {id,label,stops};
  });
  return normalized;
}

function uniformGenerator(seed) {
  let state = seed >>> 0;
  return () => {
    state = (state + 0x6D2B79F5) >>> 0;
    let x = Math.imul(state ^ state >>> 15, state | 1);
    x ^= x + Math.imul(x ^ x >>> 7, x | 61);
    return ((x ^ x >>> 14) >>> 0) / 4294967296;
  };
}

function gaussian(uniform) {
  return Math.sqrt(-2 * Math.log(1 - uniform())) * Math.cos(2 * Math.PI * uniform());
}

function precomputeTyreUse(plan, config) {
  const run = [];
  let age = config.startingAge;
  let compound = config.startingCompound;
  let lastPit = -Infinity;
  let nextStop = 0;
  for (let lap = 1; lap <= config.horizon; lap++) {
    const pit = plan.stops[nextStop]?.lap === lap;
    if (pit) {
      compound = plan.stops[nextStop++].compound;
      age = 0;
      lastPit = lap;
    }
    run.push({pit, sincePit:lap-lastPit, offset:config.tyres[compound].offset,
      ageing:config.tyres[compound].slope * age});
    age++;
  }
  return run;
}

const epsilon = 1e-9;
const mean = values => values.reduce((sum,value) => sum+value,0) / values.length;

function quantile(sorted, fraction) {
  const index = fraction * (sorted.length - 1);
  return sorted[Math.floor(index)] + (sorted[Math.ceil(index)] - sorted[Math.floor(index)]) * (index % 1);
}

function upperTenthMean(sorted) {
  const mass = sorted.length / 10;
  let sum = 0;
  for (let index = 0; index < Math.ceil(mass); index++) {
    sum += sorted[sorted.length-1-index] * Math.min(1,mass-index);
  }
  return sum / mass;
}

function summarize(deltas, regrets) {
  const sorted = [...deltas].sort((a,b) => a-b);
  const average = mean(deltas);
  return {
    mean:average, p10:quantile(sorted,.1), median:quantile(sorted,.5), p90:quantile(sorted,.9),
    min:sorted[0], max:sorted.at(-1), worstTenth:upperTenthMean(sorted),
    regret:mean(regrets), faster:sorted.filter(delta => delta < -epsilon).length / sorted.length,
    tied:sorted.filter(delta => Math.abs(delta) <= epsilon).length / sorted.length,
    monteCarloSE:Math.sqrt(deltas.reduce((sum, delta) => sum+(delta-average)**2,0) / (deltas.length-1) / deltas.length),
  };
}

export function paretoFrontier(rows) {
  return rows.filter(row=>!rows.some(other=>
    other.mean <= row.mean && other.worstTenth <= row.worstTenth
    && (other.mean < row.mean || other.worstTenth < row.worstTenth),
  )).map(row=>row.id);
}

export function pairedComparison(input, reference = 'A') {
  const config = normalizeComparison(input);
  const referenceIndex = config.plans.findIndex(plan => plan.id === reference);
  if (referenceIndex === -1) throw new RangeError('Choose a valid reference strategy.');
  const uniform = uniformGenerator(config.seed);
  const runs = config.plans.map(plan => precomputeTyreUse(plan,config));
  const deltas = runs.map(() => []);
  const regrets = runs.map(() => []);
  const pitCosts = [Math.max(0,config.greenPitLoss-config.sensitivity), config.greenPitLoss, config.greenPitLoss+config.sensitivity];
  const pitMeans = runs.map(() => [0,0,0]);
  for (let trial = 0; trial < config.draws; trial++) {
    const degradation = Math.max(0,1 + config.degVariation * gaussian(uniform));
    let neutral = false;
    const elapsed = runs.map(() => [0,0,0]);
    const warmupPending = runs.map(() => false);
    const rejoinTraffic = runs.map(() => false);
    for (let lap = 0; lap < config.horizon; lap++) {
      neutral = uniform() < (neutral ? config.neutralStay : config.neutralChance);
      const trafficDraw = uniform();
      const pitShock = config.pitVariation * gaussian(uniform);
      const pitFactor = neutral ? config.neutralPitFraction : 1;
      const tyreFactor = neutral ? config.neutralTyreFraction : 1;

      for (let index = 0; index < runs.length; index++) {
        const {pit,sincePit,offset,ageing} = runs[index][lap];
        if (pit) {
          warmupPending[index] = true;
          rejoinTraffic[index] = !neutral && trafficDraw < config.rejoinChance;
        }
        let relativePace = (offset + ageing * degradation) * tyreFactor;
        if (!neutral && warmupPending[index]) {
          relativePace += config.warmUpCost;
          warmupPending[index] = false;
        }
        if (!neutral && sincePit < 2 && rejoinTraffic[index]) relativePace += config.rejoinPenalty;
        for (let scenario = 0; scenario < pitCosts.length; scenario++) {
          const loss = pit ? Math.max(0, pitCosts[scenario] * pitFactor + pitShock) : 0;
          elapsed[index][scenario] += relativePace + loss;
        }
      }
    }
    const best = Math.min(...elapsed.map(row => row[1]));
    for (let index = 0; index < runs.length; index++) {
      for (let scenario = 0; scenario < pitCosts.length; scenario++) {
        pitMeans[index][scenario] += (elapsed[index][scenario] - elapsed[referenceIndex][scenario]) / config.draws;
      }
      deltas[index].push(elapsed[index][1] - elapsed[referenceIndex][1]);
      regrets[index].push(elapsed[index][1] - best);
    }
  }
  return {
    version:strategyVersion, reference, config, pitCosts,
    rows:config.plans.map((plan,index) => ({
      ...plan, deltas:deltas[index], pitMeans:pitMeans[index], ...summarize(deltas[index],regrets[index]),
    })),
  };
}
