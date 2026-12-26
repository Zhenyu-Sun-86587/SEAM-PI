import type { Data } from '../types.js'

const reminderTokens = 16_000

/** One development or investigation step, including all its Pi tool turns. */
export class ToolProgress {
  private readonly seen = new Set<string>()
  private previous = 0
  private idle = 0
  private turns = 0
  private reminded = false
  private suggested = false
  private sinceSuggestion = 0
  private unchangedTurns = 0
  unchangedWrite = false
  private generated = 0
  edited = false

  note(...fact: unknown[]) { this.seen.add(JSON.stringify(fact)) }

  addGeneration(tokens: number) {
    this.generated += tokens
    if (this.suggested) this.sinceSuggestion += tokens
  }

  knowledge(items: Data[], supplied: Set<string>, initial = false) {
    const before = this.seen.size
    for (const item of items) {
      const identity = item.header_path ? [item.header_path, item.line_no, item.signature] :
        item.source_path ? [item.source_path, item.section] : undefined
      if (!identity) continue
      const key = JSON.stringify(identity)
      if (supplied.has(key)) continue
      supplied.add(key)
      if (!initial) this.seen.add(key)
    }
    return this.seen.size - before
  }

  get checkSources() {
    return (this.edited && (!this.suggested || this.sinceSuggestion >= reminderTokens)) ||
      (this.unchangedWrite && this.unchangedTurns === 1)
  }

  // Count the whole batch once. Distinct queries, record IDs and predictions alone are not progress.
  finish(oracle: boolean, paused: boolean, ready: boolean,
         commission?: { tokensLeft: number; thinkingTokens: number }): Data & { hint?: string; stop?: string } {
    const added = this.seen.size - this.previous
    this.previous = this.seen.size
    const edited = this.edited
    this.edited = false
    this.unchangedTurns = this.unchangedWrite && !edited && !added ? this.unchangedTurns + 1 : 0
    this.unchangedWrite = false
    if (edited) {
      this.turns = this.generated = 0
      this.reminded = false
    } else this.turns++
    this.idle = edited || added ? 0 : this.idle + 1
    const stats = { added, edited, idle_turns: this.idle, turns_since_edit: this.turns, generated_since_edit: this.generated }
    if (oracle) {
      if (this.idle >= 4) return { ...stats, stop: 'investigation_stalled' }
      // Another tool call and a final answer can each consume a full
      // reasoning allowance, leaving no room for the evidence JSON.
      if (commission && commission.tokensLeft > 0 && commission.tokensLeft <= 2 * commission.thinkingTokens) {
        return { ...stats, signal: 'request_finding', oracle_tokens_left: commission.tokensLeft,
          hint: `Tools are paused. ${commission.tokensLeft} commission tokens remain including reasoning. ` +
            'Return concise JSON now with verdict, finding, evidence IDs, scope and next_check. Use strings for finding, scope and next_check. ' +
            'Separate observations from hypotheses. If support is missing, use unresolved and evidence=[].' }
      }
      if (this.idle === 2) return { ...stats, signal: 'conclude',
        hint: 'Two tool turns added no evidence. Return your finding now unless a distinct check would change the next action. If evidence is missing, return unresolved and name the missing check.' }
    } else if (!paused) {
      if (this.idle >= 6) return { ...stats, stop: 'development_stalled' }
      const delayed = edited && !added && this.sinceSuggestion >= reminderTokens
      if (ready && (this.unchangedTurns === 2 || delayed)) {
        const reason = delayed
          ? `Another ${this.sinceSuggestion} tokens have elapsed since the draft was ready for a compiler check.`
          : 'Two consecutive tool turns rewrote unchanged files.'
        return { ...stats, signal: 'request_decision', decision_delay_tokens: this.sinceSuggestion,
          hint: reason + ' All declared sources are present. Tools are paused for this reply. ' +
            'Decide whether to submit the current files for real compiler feedback. Return a final JSON action, for example {"action":"submit","summary":"...","branches":[]}. ' +
            'If a decision is blocked, return consult with question and criterion.' }
      }
      if (ready && edited && !this.suggested) {
        this.suggested = true
        return { ...stats, signal: 'submit_candidate',
          hint: 'All declared files are present without SEAM_TODO. If the implementation is complete, submit now for compiler feedback. End your turn with a JSON object containing "action":"submit". No tool call is needed.' }
      }
      if (this.idle === 2 || this.idle === 4) {
        this.reminded = true
        return { ...stats, signal: 'no_new_evidence', hint: this.idle === 2
          ? 'The last two tool turns added no evidence or substantive edit. Use the material already supplied. If blocked, consult with the exact missing fact and how it would change the implementation.'
          : 'Still no progress. Edit the candidate, submit a completed draft, or consult about the blocking decision. Two more unproductive tool turns will return control to the controller.' }
      }
      if (!this.reminded && (this.turns >= 4 || this.generated >= reminderTokens)) {
        this.reminded = true
        return { ...stats, signal: 'no_edit',
          hint: `No substantive edit in the last ${this.turns} tool turn${this.turns === 1 ? '' : 's'}. ` +
            'Prioritize a compilable candidate. If a specific uncertainty prevents editing, consult with the decision and the evidence you need.' }
      }
    }
    return stats
  }
}
