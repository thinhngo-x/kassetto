import { describe, expect, it } from 'vitest'
import { deviceName, deviceState, randomId } from './devices'
import type { Song } from './types'

const s = (i: number, auto = false): Song => ({ type: 'song', videoId: `vid${String(i).padStart(8, '0')}`, title: `S${i}`,
  artist: 'A', ...(auto ? { auto: true, why: 'similar', because: 'Similar to X' } : {}) })

describe('deviceName', () => {
  it('browser and system from the user agent; the installed app as such', () => {
    const android = 'Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/131.0 Mobile Safari/537.36'
    expect(deviceName(android, false)).toBe('Chrome on Android')
    expect(deviceName(android, true)).toBe('Kassetto app on Android')
    expect(deviceName('Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Version/18.0 Safari/604.1', false)).toBe('Safari on iPhone')
  })
})

describe('deviceState', () => {
  const queue = Array.from({ length: 80 }, (_, i) => s(i, i > 5))
  const base = { queue, idx: 10, playedElsewhere: ['old00000001'], autoplay: true, pos: 42, dur: 200, playing: true,
                 casting: null, closing: false }
  it('the song and the 50 after it, picks kept as picks, what already played', () => {
    const st = deviceState(base)
    expect(st.queue).toHaveLength(50)
    expect(st.queue[0].videoId).toBe(queue[10].videoId)
    expect(st.queue[0]).toMatchObject({ auto: true, because: 'Similar to X' })
    expect(st.played).toEqual(['old00000001', ...queue.slice(0, 10).map((t) => t.videoId)])
    expect(st.playing).toBe(true)
  })
  it('casting or closing: not playing here', () => {
    expect(deviceState({ ...base, casting: 'Kitchen' })).toMatchObject({ playing: false, cast: 'Kitchen' })
    expect(deviceState({ ...base, closing: true }).playing).toBe(false)
  })
})

describe('randomId', () => {
  it('works without crypto.randomUUID (plain http pages) and fits the server\'s id rule', () => {
    const real = crypto.randomUUID
    Object.defineProperty(crypto, 'randomUUID', { value: undefined, configurable: true })
    try {
      const a = randomId(), b = randomId()
      expect(a).toMatch(/^[0-9a-f]{32}$/)
      expect(a).not.toBe(b)
    } finally { Object.defineProperty(crypto, 'randomUUID', { value: real, configurable: true }) }
  })
})
