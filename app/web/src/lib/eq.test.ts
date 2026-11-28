import { describe, expect, it } from 'vitest'
import { eqPlan, PHONE_SPEAKER, type EqProfile } from './eq'

const prof: EqProfile = { id: 'x', name: 'X', by: 'y', preamp: -6, filters: [{ type: 'peaking', f: 100, gain: 4, q: 1 }] }

describe('eqPlan', () => {
  it('off or output off: flat', () => {
    for (const p of [eqPlan(false, 'headphones', prof, { bass: 3, treble: 0 }), eqPlan(true, 'off', prof, { bass: 3, treble: 0 })]) {
      expect(p).toEqual({ filters: [], preDb: -0, threshold: 0, ratio: 1, postDb: 0 })
    }
  })
  it('headphones: the profile, its preamp, bass / treble taken back from the preamp', () => {
    const p = eqPlan(true, 'headphones', prof, { bass: 2, treble: 0 })
    expect(p.filters.map((f) => f.type)).toEqual(['peaking', 'lowshelf'])
    expect(p.preDb).toBe(-8)
    expect(p.ratio).toBe(1)
  })
  it('phone speaker: its curve, compression, boosts kept from clipping and made up after', () => {
    const p = eqPlan(true, 'speaker', prof, { bass: 0, treble: 3 })
    expect(p.filters.slice(0, PHONE_SPEAKER.length)).toEqual(PHONE_SPEAKER)
    expect(p.preDb).toBe(-3)
    expect([p.threshold, p.ratio, p.postDb]).toEqual([-22, 3, 7])
  })
})
