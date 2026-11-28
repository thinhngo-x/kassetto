import { describe, expect, it } from 'vitest'
import { Play, scrobbleDue } from './play'
import type { Song } from './types'

const song = (id: string): Song => ({ type: 'song', videoId: id, title: id, artist: 'A', duration: 240 })
const A = song('aaaaaaaaaaa'), B = song('bbbbbbbbbbb')

function setup() {
  const sent: Record<string, unknown>[] = []
  return { play: new Play((b) => sent.push(b)), sent, scrobbles: () => sent.filter((b) => b.type === 'single') }
}

describe('scrobbleDue', () => {
  it('half the song or 4 minutes, songs over 30 s', () => {
    expect(scrobbleDue(119, 240)).toBe(false)
    expect(scrobbleDue(120, 240)).toBe(true)
    expect(scrobbleDue(240, 600)).toBe(true)                    // a long song: 4 minutes are enough
    expect(scrobbleDue(30, 30)).toBe(false)
  })
})

describe('Play', () => {
  it('announces "playing now" and scrobbles once', () => {
    const { play, sent, scrobbles } = setup()
    play.start(A)
    expect(sent[0]).toMatchObject({ videoId: A.videoId, type: 'playing_now' })
    play.progress(A, 100, 240); expect(scrobbles()).toHaveLength(0)
    play.progress(A, 121, 240); play.progress(A, 200, 240)
    expect(scrobbles()).toHaveLength(1)
  })

  it('a play continued elsewhere (cast mid-song, back to the phone, reload, Continue here) is not counted twice', () => {
    const { play, scrobbles } = setup()
    play.start(A); play.progress(A, 130, 240)                   // scrobbled on the phone
    const counted = play.countedFor(A)
    play.start(A, counted)                                       // the speaker continues the same play
    play.progress(A, 200, 240)
    expect(scrobbles()).toHaveLength(1)
  })

  it("one song's state never applies to another (the song changed while casting was being set up)", () => {
    const { play, scrobbles } = setup()
    play.start(A); play.progress(A, 130, 240)
    expect(play.countedFor(B)).toBe(false)                       // asked for the next song: not counted
    play.start(B, play.countedFor(B))
    play.progress(B, 130, 240)
    expect(scrobbles().map((b) => b.videoId)).toEqual([A.videoId, B.videoId])
  })

  it('progress of a song other than the one playing is ignored', () => {
    const { play, scrobbles } = setup()
    play.start(A)
    play.progress(B, 200, 240)
    expect(scrobbles()).toHaveLength(0)
    expect(play.countedFor(A)).toBe(false)
  })

  it('re-attaching to a play does not announce it again', () => {
    const { play, sent } = setup()
    play.start(A, true, false)
    expect(sent).toHaveLength(0)
    expect(play.countedFor(A)).toBe(true)
  })

  it('a song that finished between two speaker polls is scrobbled once', () => {
    const { play, scrobbles } = setup()
    play.start(A)
    play.finished(A, 240, 240); play.finished(A, 240, 240)
    expect(scrobbles()).toHaveLength(1)
    play.start(B, true)
    play.finished(B, 240, 240)                                   // already counted: nothing
    expect(scrobbles()).toHaveLength(1)
  })
})
