import { describe, expect, it } from 'vitest'
import { hue } from './img'
import { palette } from './theme.svelte'

describe('theme colours', () => {
  it('reads a cover colour as hue and saturation', () => {
    expect(hue([255, 0, 0])).toEqual([0, 100])
    expect(hue([0, 0, 255])[0]).toBe(240)
    expect(hue([128, 128, 128])).toEqual([0, 0])
  })
  it('makes a light accent on dark, a deep one on light, saturation kept in range', () => {
    expect(palette(215, 100, false).accent).toBe('hsl(215 85% 68%)')
    expect(palette(215, 10, true)).toEqual({ accent: 'hsl(215 35% 40%)', accentFg: '#fff', tint: 'hsl(215 35% 90%)', tintSoft: 'hsl(215 35% 95%)' })
  })
})
