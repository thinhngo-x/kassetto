// One play of one song, wherever it plays (this device, the Cast speaker, handed between them or from another
// device): "playing now" once, the ListenBrainz scrobble once. The state belongs to the song it was started for,
// so it can't be carried onto another song by accident (the bugs behind two reviews of mid-song casting).
import type { Song } from './types'

/** The scrobble rule (ListenBrainz / Last.fm): a song over 30 s, heard to half of it or 4 minutes. */
export function scrobbleDue(pos: number, dur: number) {
  return dur > 30 && pos >= Math.min(240, dur / 2)
}

export type Listen = (body: Record<string, unknown>) => void

export class Play {
  private vid: string | null = null
  private counted = false

  /** send: posts to /api/listen (injected, so this can be tested without a server). */
  constructor(private send: Listen) {}

  /** A song starts (or continues: counted = it was already scrobbled elsewhere / before a reload).
   *  nowPlaying: tell ListenBrainz it's playing now (not when re-attaching to a play already announced). */
  start(t: Song, counted = false, nowPlaying = true) {
    this.vid = t.videoId
    this.counted = counted
    if (nowPlaying) this.send({ ...t, type: 'playing_now' })
  }

  /** Whether *this* song's play was scrobbled (another song's state never counts). */
  countedFor(t: Song | undefined) {
    return !!t && t.videoId === this.vid && this.counted
  }

  /** Progress of the playing song: scrobbles once when it's due. */
  progress(t: Song | undefined, pos: number, dur: number) {
    if (!t || t.videoId !== this.vid || this.counted || !scrobbleDue(pos, dur)) return
    this.counted = true
    this.send({ ...t, type: 'single', listened_at: Math.floor(Date.now() / 1000 - pos) })
  }

  /** The song ended as finished between two progress checks (the speaker's poll): scrobble it if it wasn't. */
  finished(t: Song, pos: number, dur: number) {
    if (t.videoId !== this.vid || this.counted || dur <= 30) return
    this.counted = true
    this.send({ ...t, type: 'single', listened_at: Math.floor(Date.now() / 1000 - pos) })
  }
}
