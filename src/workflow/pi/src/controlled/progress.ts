import type { Data } from '../types.js'

/** One development or investigation step, including all its Pi tool turns. */
export class ToolProgress {
  private readonly seen = new Set<string>()
  private previous = 0
  private idle = 0
  private turns = 0
  private reminded = false
  private suggested = false
  generated = 0
  edited = false

  note(...fact: unknown[]) { this.seen.add(JSON.stringify(fact)) }

  knowledge(items: Data[], initial = false) {
    const before = this.seen.size
    for (const item of items) {
      if (item.header_path) this.note(item.header_path, item.line_no, item.signature)
      else if (item.source_path) this.note(item.source_path, item.section)
    }
    if (initial) this.previous = this.seen.size
    return this.seen.size - before
  }

  get checkSources() { return this.edited && !this.suggested }

  // Count the whole batch once. Distinct queries, record IDs and predictions alone are not progress.
  finish(oracle: boolean, paused: boolean, ready: boolean): Data & { hint?: string; stop?: string } {
    const added = this.seen.size - this.previous
    this.previous = this.seen.size
    const edited = this.edited
    this.edited = false
    if (edited) {
      this.turns = this.generated = 0
      this.reminded = false
    } else this.turns++
    this.idle = edited || added ? 0 : this.idle + 1
    const stats = { added, edited, idle_turns: this.idle, turns_since_edit: this.turns, generated_since_edit: this.generated }
    if (oracle) {
      if (this.idle >= 4) return { ...stats, stop: 'investigation_stalled' }
      if (this.idle === 2) return { ...stats, signal: 'conclude',
        hint: 'Two tool turns added no evidence. Return your finding now unless a distinct check would change the next action. If evidence is missing, return unresolved and name the missing check.' }
    } else if (!paused) {
      if (this.idle >= 6) return { ...stats, stop: 'development_stalled' }
      if (ready) {
        this.suggested = true
        return { ...stats, signal: 'submit_candidate',
          hint: 'All declared files are present without SEAM_TODO. If the implementation is complete, submit now for compiler feedback. This is not a build result.' }
      }
      if (this.idle === 2 || this.idle === 4) {
        this.reminded = true
        return { ...stats, signal: 'no_new_evidence', hint: this.idle === 2
          ? 'The last two tool turns added no evidence or substantive edit. Use the material already supplied. If blocked, consult with the exact missing fact and how it would change the implementation.'
          : 'Still no progress. Edit the candidate, submit a completed draft, or consult about the blocking decision. Two more unproductive tool turns will return control to the controller.' }
      }
      if (!this.reminded && (this.turns >= 4 || this.generated >= 16_000)) {
        this.reminded = true
        return { ...stats, signal: 'no_edit',
          hint: 'No substantive edit yet in this step. Prioritize a compilable candidate. If a specific uncertainty prevents editing, consult with the decision and the evidence you need.' }
      }
    }
    return stats
  }
}
