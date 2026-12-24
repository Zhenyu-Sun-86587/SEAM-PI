import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import { parse } from 'yaml'
import { conditionDecision, reference, resolve } from '../src/workflow/expressions.js'
import type { Scope, Workflow } from '../src/workflow/types.js'

const scope: Scope = {
  state: { shared: 'state', phase: { ok: true } }, context: { shared: 'context', zero: 0, quoted: "x' or true or 'x", numericText: '3' },
  globals: { shared: 'global', threshold: 3 }, loop_vars: { shared: 'variable' },
  loop_state: { shared: 'loop', count: 3, operator_passed: false, error_analysis: { repair_role: 'operator_fixer' }, evaluation_classification: { repair_role: 'operator_environment_fixer' } },
  step_outputs: { shared: 'step', phase: { ok: false }, items: [1, 2] }, loop_history: [{ iteration: 1 }],
}

test('reference interpolation respects scope precedence, value types and defaults', () => {
  const cases: [string, unknown][] = [
    ['${shared}', 'state'], ['${phase.ok}', false], ['${state.phase.ok}', true],
    ['${context.zero}', 0], ['${missing}', null], ['${missing | default false}', false],
    ['${context.zero | default 9}', 0], ['${items.0}', [1, 2]],
    ['${loop_history}', [{ iteration: 1 }]], ['${state.*}', { shared: 'state', phase: { ok: true } }],
    ['value=${missing}/${phase.ok}', 'value=None/False'], ['42', '42'], ['true', 'true'],
  ]
  for (const [expression, expected] of cases) assert.deepEqual(resolve(expression, scope), expected, expression)
  assert.equal(reference('phase.ok', scope), false)
})

const enhancedScope = { ...scope, globals: { ...scope.globals, review_fail_closed: true } }

test('phase modes differ in precedence and syntax; stop conditions always use loop scope and fail closed', () => {
  type Expected = boolean | 'error'
  const cases: [expression: string, basic: Expected, enhanced: Expected, stop: Expected][] = [
    ['true', true, true, true], ['TRUE', true, true, true], ['false', false, false, false],
    ['0', false, false, false], ['1', true, true, true], ['', false, false, false],
    ['${phase.ok}', false, false, true], ['${missing}', false, false, true],
    ['${loop_state.count} >= 3', true, true, 'error'], ['$.count >= 3', true, true, true],
    ['$.quoted == $.quoted', true, true, true], ["$.quoted == 'expected'", false, false, false],
    ['$.numericText == 3', false, false, false],
    ["$.error_analysis.repair_role == 'operator_fixer'", true, true, true],
    ["$.error_analysis.repair_role == 'none'", false, false, false],
    ['shared == step', true, true, false], ['true or false and false', false, true, false],
    ['true or 1 < null', 'error', 'error', 'error'], ['not false', true, true, true],
    ["'x' in 'xyz'", true, true, true], ['1 == true', true, true, true], ['null == false', false, false, false],
    ['1 < 2 < 3', true, true, true], ['1 < 2 < 1', true, false, true],
    ["'x' not in 'abc'", true, true, true], ["'x' not in 'xyz'", true, false, true],
    ['(', 'error', 'error', 'error'], ['@', false, 'error', false],
    ["'unterminated", true, 'error', true], ['true garbage', true, 'error', true],
  ]
  for (const [expression, basic, enhanced, stop] of cases) {
    for (const [current, phase] of [[scope, basic], [enhancedScope, enhanced]] as const) {
      for (const [isStop, expected] of [[false, phase], [true, stop]] as const) {
        const actual = conditionDecision(expression, current, isStop)
        const label = `${isStop ? 'stop' : 'phase'} (enhanced=${current === enhancedScope}): ${expression}`
        assert.equal(Boolean(actual.error), expected === 'error', label)
        assert.equal(actual.matched, expected === 'error' ? !isStop : expected, label)
      }
    }
  }
})

test('KernelBench phase and stop conditions select the expected repair path in both modes', async () => {
  const workflow = parse(await readFile(new URL('../../../src/workflow/npu_kernelbench_custom_op.yaml', import.meta.url), 'utf8')) as Workflow
  const loop = workflow.sub_workflows!.operator_repair_loop!
  const cases = [
    { state: {}, phases: ['analyze_operator_failure', 'fix_operator', 'pack_repaired_operator'], stops: [] },
    { state: { operator_artifact_state: { rebuild_required: true }, error_analysis: { repair_role: 'operator_environment_fixer' } }, phases: ['prepare_operator', 'pack_prepared_operator', 'analyze_operator_failure', 'fix_operator_environment'], stops: [] },
    { state: { operator_passed: true }, phases: [], stops: ['success'] },
    { state: { error_analysis: { repair_role: 'none' } }, phases: ['analyze_operator_failure'], stops: ['failure'] },
    { state: { stagnation_count: 3 }, phases: ['analyze_operator_failure', 'fix_operator', 'pack_repaired_operator'], stops: ['stagnation'] },
  ]
  for (const current of [scope, enhancedScope]) {
    for (const { state, phases, stops } of cases) {
      const active = { ...current, loop_state: { ...current.loop_state, stagnation_count: 0, ...state } }
      const matches = (expression: string, stop = false) => {
        const decision = conditionDecision(expression, active, stop)
        assert.equal(decision.error, undefined, expression)
        return decision.matched
      }
      assert.deepEqual([...workflow.phases, ...loop.phases].filter(phase => phase.condition && matches(phase.condition)).map(phase => phase.id), phases)
      assert.deepEqual(loop.stop_conditions!.filter(stop => matches(stop.condition, true)).map(stop => stop.status), stops)
    }
  }
})
