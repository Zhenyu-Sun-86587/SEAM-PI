import type { Data } from '../types.js'

export interface Version {
  id: string
  run_id: string
  implementation_sha256: string
  input_risk: boolean
  candidate_sha256: string
  snapshot: string
  changes: string
  changes_path: string
  files: Record<string, string>
}
export interface Row {
  uuid: string
  status: string
  phase: string
  input_fingerprint: string | null
  library_id: string | null
  input_source: string | null
  seed: number | null
  device: number | null
  requested: { device: number | null; sync: string | null; seed: number | null }
  sync: string | null
  position: number
  log: string
  error_details?: unknown
  independent_inputs: boolean
  input_risk: boolean
  missing: string[]
}
export interface Observation {
  id: string
  kind: string
  run_id: string
  version_id: string
  candidate_sha256: string
  mode: 'compile' | 'probe' | 'full'
  exit_code: number | null
  status: string
  attribution?: string
  metrics?: Data
  summary?: string
  expected: string[]
  rows: Row[]
  order: string[]
  malformed: number[]
  input_risk: boolean
  selection?: Data
  diagnostic?: Data
  artifacts: Record<string, string>
  build_id?: string
  stderr?: string
  error_lookup?: Data
}
export function belongsTo(version: Version, result: Observation) {
  return result.version_id === version.id && result.run_id === version.run_id &&
    result.candidate_sha256 === version.candidate_sha256
}
export function covers(ids: string[], result: Observation): boolean {
  const needed = new Set(ids)
  if (!ids.length || needed.size !== ids.length || ids.some(id => !id.trim()) ||
      result.malformed.length || result.rows.length !== ids.length) return false
  return result.rows.every(row => needed.delete(row.uuid)) && needed.size === 0
}
export function valid(result: Observation) {
  return result.status === 'completed' && result.exit_code === 0 && ['probe', 'full'].includes(result.mode)
    && covers(result.expected, result) && !['environment', 'reference', 'harness'].includes(result.attribution ?? '')
    && result.rows.every(row => !['reference', 'input_gen'].includes(row.phase) && !!row.status && row.status !== 'UNKNOWN')
    && (result.mode !== 'probe' || result.rows.every((row, i) => row.uuid === result.expected[i]))
    && (result.mode !== 'full' || result.metrics?.valid_evaluation === true)
}
export function fullPass(version: Version, ids: string[], result: Observation) {
  return belongsTo(version, result) && result.mode === 'full' && valid(result) &&
    result.metrics?.operator_passed === true && result.metrics.trace_complete === true &&
    covers(ids, result) && result.rows.every(row => row.status === 'PASSED')
}
export function bad(result: Observation) { return result.rows.filter(row => row.status !== 'PASSED') }
export function failedSignature(result: Observation) {
  if (result.diagnostic?.signature) return String(result.diagnostic.signature)
  return JSON.stringify(bad(result).map(r => [r.uuid, r.status, r.phase]).sort())
}
export function caseDelta(ids: string[], result: Observation, previous: Map<string, Row>) {
  const now = new Map(result.rows.map(row => [row.uuid, row]))
  const changes: Record<'new' | 'still' | 'fixed' | 'not_run', string[]> = { new: [], still: [], fixed: [], not_run: [] }
  for (const id of ids) {
    const row = now.get(id)
    const prior = previous.get(id)
    const failed = prior && prior.status !== 'PASSED'
    if (!row) changes.not_run.push(id)
    else if (row.status !== 'PASSED') changes[failed ? 'still' : 'new'].push(id)
    else if (failed) changes.fixed.push(id)
  }
  return changes
}
export function comparable(a: Row, b: Row, inputs = true) {
  return a.uuid === b.uuid && a.library_id !== null && a.library_id === b.library_id &&
    a.input_fingerprint !== null && a.input_fingerprint === b.input_fingerprint && a.seed !== null && a.seed === b.seed &&
    a.input_source !== null && b.input_source !== null &&
    (!inputs || a.input_source === b.input_source && a.independent_inputs === b.independent_inputs) &&
    a.device !== null && a.device === b.device && !!a.sync && !!b.sync &&
    [a, b].every(r => (r.requested.device == null || r.device === r.requested.device) &&
      (r.requested.sync == null || r.sync === r.requested.sync))
}
/** Preserve the actual failing trial. A new build may have a different binary. */
export interface Regression {
  uuid: string
  comparison: string
  direction: string
  trial: Observation
}
export function matchesRegression(original: Observation, result: Observation, buildId?: string) {
  return result.mode === 'probe' && result.kind === 'regression' && valid(result) && !!buildId &&
    result.rows.length === original.rows.length && result.rows.every((row, index) => {
      const prior = original.rows[index]!
      return !row.missing.length && !!prior.sync && row.sync === prior.sync && row.sync === row.requested.sync &&
        row.uuid === prior.uuid && row.device === prior.device && row.device === row.requested.device &&
        row.input_source === prior.input_source && row.independent_inputs === prior.independent_inputs &&
        row.seed === prior.seed && row.input_fingerprint === prior.input_fingerprint && row.library_id === buildId
    })
}
/** Independent copies have a different origin. Compare their initial fingerprint and
 * seed against every known input, even if a full runner omits some metadata. */
export function mismatchedInputs(check: Observation, baselines: Observation[], configuredSeed: unknown) {
  const prior = baselines.map(run => new Map(run.rows.map(row => [row.uuid, row])))
  return check.rows.filter(row => {
    if (Number.isSafeInteger(configuredSeed) && configuredSeed !== row.seed) return true
    return prior.some(rows => {
      const baseline = rows.get(row.uuid)
      return baseline && (baseline.seed !== null && baseline.seed !== row.seed ||
        baseline.input_fingerprint !== null && baseline.input_fingerprint !== row.input_fingerprint)
    })
  }).map(row => row.uuid)
}
export interface Trial { uuids: string[]; sync: 'async' | 'blocking'; independent?: boolean }
export interface Comparison {
  id: string
  version_id: string
  candidate_sha256: string
  uuid: string
  factor: string
  prediction: string
  falsifier: string
  evidence: string[]
  failed_evidence?: string
  measured: Data[]
  comparable: boolean
  stable: boolean
  applies_to_pause?: boolean
  eliminated?: string
  fix_direction?: string
}
export function compare(id: string, version: Version, request: Data, trials: Trial[], observations: Observation[]): Comparison {
  const { uuid, factor, prediction, falsifier } = request as Record<string, string>
  const rows = observations.map(obs => obs.rows.find(r => r.uuid === uuid))
  const result: Comparison = {
    id, version_id: version.id, candidate_sha256: version.candidate_sha256,
    uuid: uuid!, factor: factor!, prediction: prediction!, falsifier: falsifier!,
    evidence: observations.map(o => o.id),
    measured: rows.map((r, index) => ({ id: observations[index]!.id, order: observations[index]!.order, ...r })),
    comparable: false, stable: false,
  }
  const first = rows[0]
  if (!first || observations.length !== trials.length || trials.length < 2 || trials.length % 2 ||
      new Set(result.evidence).size !== trials.length || observations.some((obs, index) => {
    const row = rows[index]
    const arm = rows[index % 2]
    const trial = trials[index]!
    return !row || !arm || !belongsTo(version, obs) || !valid(obs) || obs.mode !== 'probe' ||
      !comparable(arm, row) || arm.sync !== row.sync ||
      !comparable(first, row, factor !== 'inputs') || row.sync !== trial.sync ||
      row.independent_inputs !== !!trial.independent || JSON.stringify(obs.order) !== JSON.stringify(trial.uuids)
  })) return result
  if (factor === 'order') {
    // Changing the batch size or any other workload's inputs would introduce
    // another factor. Move the target to the front and keep the rest in order.
    const reference = new Map(observations[0]!.rows.map(row => [row.uuid, row]))
    const others = observations[0]!.order.filter(key => key !== uuid)
    if (observations.some(obs => obs.rows.length !== reference.size ||
        JSON.stringify(obs.order.filter(key => key !== uuid)) !== JSON.stringify(others) ||
        obs.rows.some(row => {
          const prior = reference.get(row.uuid)
          return !prior || !comparable(prior, row) || row.sync !== 'async' ||
            row.independent_inputs !== first.independent_inputs
        }))) return result
  }
  result.comparable = true
  const codes = rows.map(row => `${row!.status}/${row!.phase}`)
  result.stable = rows.length >= 4 && codes.every((code, index) => code === codes[index % 2])
  if (!result.stable) return result
  const second = rows[1]!
  const firstFailed = first.status !== 'PASSED'
  if (firstFailed === (second.status !== 'PASSED')) return result
  if (factor === 'blocking' && first.sync === 'async' && second.sync === 'blocking' &&
      first.independent_inputs === second.independent_inputs &&
      observations.every(obs => obs.order.length === 1)) {
    result.eliminated = 'a preceding workload is necessary for the failure'
    result.fix_direction = 'synchronization'
  } else if (factor === 'order' && firstFailed && first.sync === second.sync &&
      first.position > 0 && second.position === 0) {
    result.eliminated = 'changing blocking is necessary for the difference'
    result.fix_direction = 'order'
  } else if (factor === 'inputs' && !firstFailed && !first.independent_inputs && second.independent_inputs &&
      first.sync === 'async' && second.sync === 'async' && observations.every(obs => obs.order.length === 1)) {
    result.eliminated = 'independent candidate inputs pass'
    result.fix_direction = 'inputs'
  }
  // Keep evidence in execution order. The failed arm can be the second one.
  if (result.fix_direction) result.failed_evidence = observations[firstFailed ? 0 : 1]!.id
  return result
}
