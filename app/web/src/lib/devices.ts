// This browser / installed app as your other devices see it, and what it tells them (Home: "Playing on …").
import { store } from './api'
import { withPick } from './songs'
import type { Song } from './types'

/** A name from the user agent: "Chrome on Android", "Kassetto app on iPhone". */
export function deviceName(ua = navigator.userAgent, standalone = matchMedia('(display-mode: standalone)').matches) {
  const os = /iPhone/.test(ua) ? 'iPhone' : /iPad/.test(ua) ? 'iPad' : /Android/.test(ua) ? 'Android'
    : /Mac OS X/.test(ua) ? 'Mac' : /Windows/.test(ua) ? 'Windows' : /Linux/.test(ua) ? 'Linux' : 'a device'
  const br = /Edg\//.test(ua) ? 'Edge' : /Firefox\//.test(ua) ? 'Firefox' : /Chrome\//.test(ua) ? 'Chrome'
    : /Safari\//.test(ua) ? 'Safari' : 'Browser'
  return `${standalone ? 'Kassetto app' : br} on ${os}`
}

/** A random id, kept in this browser. */
export function deviceId(): string {
  const id = store.get('deviceId', '')
  if (id) return id
  const fresh = randomId(); store.set('deviceId', fresh); return fresh
}

/** 32 random hex digits. Not crypto.randomUUID(): browsers only have it on https / localhost, and Kassetto is often
 *  opened over plain http by address or name on a home network (it crashed the app there). */
export function randomId(): string {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, '0')).join('')
}

/** Another of your devices and what it plays (GET /api/devices). */
export interface Device { id: string; name: string; ts: number; live: boolean; playing: boolean; cast: string | null
  song: Song; pos: number; dur: number; idx: number; queue: Song[]
  played: string[]; autoplay: boolean | null                     // its radio session: what played, autoplay on?
  kind?: 'speaker'; by?: string | null }                         // the Cast speaker, reported by the server

export interface Here { queue: Song[]; idx: number; playedElsewhere: string[]; autoplay: boolean; pos: number; dur: number
  playing: boolean; casting: string | null; closing: boolean }

/** What this device reports (POST /api/device): the song and the 50 after it, the radio session (what already
 *  played, autoplay on), the position. Casting: not "playing" here (the server shows the speaker itself). */
export function deviceState(h: Here) {
  return {
    queue: h.queue.slice(h.idx, h.idx + 50).map(withPick), idx: 0,
    played: [...h.playedElsewhere, ...h.queue.slice(0, h.idx).map((t) => t.videoId)].slice(-100),
    autoplay: h.autoplay, pos: h.pos, dur: h.dur,
    playing: !h.closing && !h.casting && h.playing, cast: h.casting,
  }
}
