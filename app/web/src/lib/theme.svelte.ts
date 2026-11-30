// Appearance, per device (localStorage): light / dark / the system's, and the main colour, either taken from the
// playing song's cover (the default) or one the person picks. Colours are made from a hue, in two versions: a light
// accent with deep tints on the dark theme, a deeper accent with pale tints on the light one.
import { store } from './api'
import { dominant, hue } from './img'

export type Mode = 'system' | 'dark' | 'light'
/** 'cover', 'pink' (Kassetto's own, the stylesheet's colours) or a name from COLOURS. */
export type Accent = string

export const COLOURS: { id: string; label: string; hue: number; sat: number }[] = [
  { id: 'pink', label: 'Pink', hue: 342, sat: 100 },
  { id: 'red', label: 'Red', hue: 4, sat: 80 },
  { id: 'orange', label: 'Orange', hue: 24, sat: 85 },
  { id: 'gold', label: 'Gold', hue: 42, sat: 80 },
  { id: 'green', label: 'Green', hue: 145, sat: 55 },
  { id: 'teal', label: 'Teal', hue: 178, sat: 60 },
  { id: 'blue', label: 'Blue', hue: 215, sat: 85 },
  { id: 'violet', label: 'Violet', hue: 262, sat: 75 },
]

/** The accent and tints for a hue, on a dark or a light background. */
export function palette(h: number, s: number, light: boolean) {
  const sat = Math.round(Math.min(85, Math.max(35, s)))
  return light
    ? { accent: `hsl(${h} ${sat}% 40%)`, accentFg: '#fff',
        tint: `hsl(${h} ${Math.min(60, sat)}% 90%)`, tintSoft: `hsl(${h} ${Math.min(50, sat)}% 95%)` }
    : { accent: `hsl(${h} ${sat}% 68%)`, accentFg: '#14060b',
        tint: `hsl(${h} ${Math.min(60, sat)}% 22%)`, tintSoft: `hsl(${h} ${Math.min(50, sat)}% 14%)` }
}

const dark = typeof matchMedia === 'function' ? matchMedia('(prefers-color-scheme: dark)') : null   // null in tests

class Theme {
  mode = $state<Mode>(store.get('theme:mode', 'system'))
  accent = $state<Accent>(store.get('theme:accent', 'cover'))
  /** The system's preference, followed while mode is 'system'. */
  private systemDark = $state(dark?.matches ?? true)
  private cover: string | null = null
  private coverHue: [number, number] | null = null

  constructor() {
    dark?.addEventListener('change', (e) => { this.systemDark = e.matches; this.apply() })
  }

  get light() { return this.mode === 'light' || (this.mode === 'system' && !this.systemDark) }

  setMode(m: Mode) { this.mode = m; store.set('theme:mode', m); this.apply() }
  setAccent(a: Accent) { this.accent = a; store.set('theme:accent', a); this.apply() }

  /** The playing song's cover (used while accent is 'cover'). */
  async setCover(thumb: string | null | undefined) {
    if (!thumb || thumb === this.cover) return
    this.cover = thumb
    const c = await dominant(thumb)
    if (this.cover !== thumb) return                       // another song started meanwhile
    this.coverHue = c ? hue(c) : null
    this.apply()
  }

  /** Puts the colours on the page (inline custom properties override the stylesheet's). */
  apply() {
    const root = document.documentElement, st = root.style
    if (this.mode === 'system') delete root.dataset.theme
    else root.dataset.theme = this.mode
    const pick = COLOURS.find((c) => c.id === this.accent)
    const hs: [number, number] | null = this.accent === 'cover' ? this.coverHue
      : pick && pick.id !== 'pink' ? [pick.hue, pick.sat] : null
    const keys = ['--accent', '--accent-fg', '--tint', '--tint-soft'] as const
    if (!hs) keys.forEach((k) => st.removeProperty(k))     // the stylesheet's own (Kassetto pink)
    else {
      const p = palette(hs[0], hs[1], this.light)
      st.setProperty('--accent', p.accent)
      st.setProperty('--accent-fg', p.accentFg)
      st.setProperty('--tint', p.tint)
      st.setProperty('--tint-soft', p.tintSoft)
    }
    this.chrome()
  }

  /** The browser's / installed app's bar: the tint while the full player is open, else the background. */
  chrome(full = this.full) {
    this.full = full
    const css = getComputedStyle(document.documentElement)
    const c = css.getPropertyValue(full ? '--tint' : '--bg').trim()
    if (c) document.querySelector('meta[name="theme-color"]')?.setAttribute('content', c)
  }
  private full = false
}

export const theme = new Theme()
