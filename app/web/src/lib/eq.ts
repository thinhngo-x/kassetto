// Headphone correction / speaker tuning, as a plan the player wires into Web Audio:
// preamp -> filters (an AutoEq profile, or the phone-speaker curve) -> bass / treble -> compressor -> make-up gain.

export type Output = 'headphones' | 'speaker' | 'off'
export interface Filter { type: BiquadFilterType; f: number; gain: number; q: number }
export interface EqProfile { id: string; name: string; by: string; kind?: string; preamp: number; filters: Filter[] }
export interface Tone { bass: number; treble: number }

/** Generic tuning for a phone / laptop speaker: drop the bass it can't play (less distortion and rattle when loud),
 *  a touch of upper-bass warmth, less boxiness and harshness, a little air; compression is added in the graph. */
export const PHONE_SPEAKER: Filter[] = [
  { type: 'highpass', f: 150, gain: 0, q: 0.7 },
  { type: 'peaking', f: 300, gain: 2, q: 1 },
  { type: 'peaking', f: 1000, gain: -1, q: 1 },
  { type: 'peaking', f: 3200, gain: -2, q: 1.5 },
  { type: 'highshelf', f: 9000, gain: 1.5, q: 0.7 },
]

export interface EqPlan { filters: Filter[]; preDb: number; threshold: number; ratio: number; postDb: number }

/** What to apply. Off (or output "off") = flat. Boosts are taken back in the preamp so they can't clip; on a small
 *  speaker, gentle compression so quiet parts carry, then the level made up. */
export function eqPlan(on: boolean, output: Output, eq: EqProfile | null, tone: Tone): EqPlan {
  const active = on && output !== 'off'
  const head = active && output === 'headphones' ? eq : null
  const spk = active && output === 'speaker'
  const t = active ? tone : { bass: 0, treble: 0 }
  const filters = [...(head?.filters ?? []), ...(spk ? PHONE_SPEAKER : [])]
  if (t.bass) filters.push({ type: 'lowshelf', f: spk ? 250 : 120, gain: t.bass, q: 0.7 })
  if (t.treble) filters.push({ type: 'highshelf', f: 6000, gain: t.treble, q: 0.7 })
  const boost = Math.max(0, ...filters.filter((x) => x.type !== 'highpass').map((x) => x.gain))
  const preDb = head ? Math.min(0, head.preamp) - Math.max(0, t.bass, t.treble) : -boost
  return { filters, preDb, threshold: spk ? -22 : 0, ratio: spk ? 3 : 1, postDb: spk ? 4 + boost : 0 }
}
