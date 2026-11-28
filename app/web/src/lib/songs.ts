// Copies of songs for the queue: plain (what a song is) or with what autoplay knows about it.
import type { Song } from './types'

export const plain = (s: Song): Song => ({ type: 'song', videoId: s.videoId, title: s.title, artist: s.artist,
                                            album: s.album, duration: s.duration, thumb: s.thumb })

/** A song with what autoplay knows about it (an autoplay pick and its reason): a radio session moved to another
 *  device stays one. */
export const withPick = (s: Song): Song => ({ ...plain(s), ...(s.auto ? { auto: true } : {}),
                                               ...(s.why ? { why: s.why } : {}), ...(s.because ? { because: s.because } : {}) })
