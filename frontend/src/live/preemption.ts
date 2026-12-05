/** Which junctions are being held for an ambulance, read from the controller's own reasons. */
import type { LiveDecision } from './state';

export const PREEMPT_MARK = 'EMERGENCY PRE-EMPT';
/** A pre-empting controller decides again within this many simulated seconds. */
export const PREEMPT_WINDOW_SEC = 12;

/** `decisions` newest first. Only the latest decision of a junction counts. */
export function preemptedJunctions(
  decisions: readonly LiveDecision[],
  now: number,
): readonly string[] {
  const seen = new Set<string>();
  const result: string[] = [];
  for (const decision of decisions) {
    if (seen.has(decision.tls_id)) continue;
    seen.add(decision.tls_id);
    if (now - decision.t <= PREEMPT_WINDOW_SEC && decision.reason.includes(PREEMPT_MARK)) {
      result.push(decision.tls_id);
    }
  }
  return result.sort();
}
