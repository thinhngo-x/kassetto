# The recommender

The code is in `app/recsys/`; `recsys/__init__.py` has the overview. In short:

## Signals

- **Listens**, weighted by how much you heard: finished (≥ 80 %) +1; left in the first 10 seconds −1.2; left before
  30 % somewhat negative; most of it mildly positive. Only real choices count: pressing *next* early is a skip
  (undone if you go back within 20 s); errors, songs that never started, and switching to something else are not.
- **Likes** (❤️) are the strongest signal; *Hide from recommendations* removes that one song. There is no dislike.
- **Implicit signals:** replays, adding to / removing from the queue, picking a song from *Up next*, jumping past
  one, leaving autoplay for something you chose, searching, opening lyrics, rewinding, turning it up.
- Optional: **ListenBrainz** listens from your other players, and old **Spotify** history (a small, capped boost
  for artists you already play).

## Taste

- **Long-term:** artist affinity and per-song scores, decayed with a 45-day half-life; listens from the same part
  of the day count 50 % more. In circles, people's data counts at the circle's blend.
- **This session** (plays less than 30 minutes apart): the sound of what you kept vs rejected, and your mood about
  each artist right now.
- **Sound** (with the embed service): CLAP fingerprints of your favourites, clustered into taste groups.
- **Boredom:** passing over and leaving autoplay raises it, finishing autoplay picks lowers it (3-hour half-life).
  While high, picks lean away from the familiar.

## Picking songs (`ranking.rank`)

1. **Candidates** from several sources: the seed song's radio, radios of your favourites, ListenBrainz
   collaborative filtering (with an account), sound neighbours of your taste clusters, and songs that listeners
   of the seed / your favourites also play (ListenBrainz Labs
   "similar recordings", from everyone's listening sessions; no account needed). The last one: each YouTube Music
   song is matched to a MusicBrainz recording by artist and title, preferring one that has similarity data (the
   same song on a compilation often has none); recordings with fewer than 10 similar ones are skipped; results map
   back to YouTube Music songs by the same artist (not covers); everything is cached. Coverage depends on what
   ListenBrainz users play: rich for much Western, K-pop or French music, empty for some regions (tried: Vietnamese
   pop).
2. **Features** per candidate: similarity to the seed, artist affinity, sound vs your taste, sound vs this session,
   artist mood this session, new artist, recent repeats, past skips, liked, your own history with the song, how it
   relates to you (familiar / a new artist) and which source it came from (both: a new artist found by
   collaborative filtering counts as each), so the ranker learns per person what every source is worth.
3. **Score** = features × weights *drawn* from your learned model (Thompson sampling: where the model is unsure,
   the draw varies, so uncertain options get tried now and then), reshaped by boredom.
4. **Selection:** best score first, with rules: never the same artist twice in a row, at most 3 per artist, and
   songs you know (liked, or a high score of your own) between a floor and a cap of the picks: Autoplay's mix in
   Settings, per person: *More of mine* 50-65 %, *Balanced* 30-45 % (the default), *More new* 0-35 % (how every
   ranking worked before 0.4.0; boredom lowers both). Below the floor the best song you know goes next. A source only
   gets a slot with a song that scores well (sources used to take turns, which let one win with a poor song).
   Why the floor: on a real install 85 % of Autoplay's picks were songs never played before, though ~25 songs you
   know were among the candidates of each ranking and were finished more often (0.73 vs 0.54); the scores alone
   kept them out. On `recsys.synth` (8 seeds x 60 sessions, learning on): picks finished 54.9 % (More new),
   61.4 % (Balanced, +6.4 ± 1.2), 78.4 % (More of mine, +23.5 ± 1.8); artists per pick 0.77 / 0.71 / 0.64.
5. **Flow:** the picks are reordered so each song is the one closest in sound to the previous (within a few places).
6. **Because:** each pick gets a specific reason.

## Learning

Every pick is logged with its features (table `impressions`). When its outcome arrives (finished, half-heard,
skipped, liked, picked from *Up next*, jumped past, left behind), the pick gets a label from 0 to 1 and the
person's model is refitted (`recsys/learn.py`):

- **Pairwise:** each outcome is compared with the ones just before it; when you kept one pick and not another, the
  model learns that the kept one should have scored higher (as in RankNet / BPR). It learns the *order*, which is
  all ranking needs.
- **Bayesian:** the prior is the hand-tuned weights (times a scale fitted to the data), the fit is the most likely
  weights given your outcomes (Newton's method), with an uncertainty per weight (Laplace approximation, as in
  Chapelle & Li, "An Empirical Evaluation of Thompson Sampling"). With little data the ranker behaves as it
  started; recent outcomes count more than old ones (~300-outcome memory).
- Your last 2,000 labelled picks are refitted after every outcome; it takes milliseconds.

Why not online logistic regression (the first version): it predicted the *probability* of finishing, and the
hand-tuned weights were never calibrated probabilities, so its steps went into shrinking every weight rather than
reordering them. On the synthetic listener it made picks worse (below).

## Measuring it

- `python -m recsys.evaluate [user]`: on your labelled picks, the AUC (how often a song you kept scored above one
  you didn't) of each pick's score *as it was served*, before its outcome was learned (the honest number); the
  starting vs current weights re-scoring the same picks (in-sample, flatters the current ones); each feature
  alone; the weights with their uncertainty; the keep rate per source; and **off-policy** estimates (below).
- **Off-policy evaluation:** every ranking logs its whole candidate set (table `rankings`, kept 120 days) and each
  pick's propensity, i.e. its chance of being in the batch under the ranker that served it (estimated by
  re-running the selection with 30 fresh draws). `evaluate` replays another ranker (the start weights; the current
  weights with and without exploration) on those candidate sets and reweights the logged outcomes by the ratio of
  chances (self-normalised inverse propensity scoring). It can judge a ranker before it serves you anything, but
  only within what was explored: the effective sample size (ESS) says how many picks the estimate is worth.
  Thompson draws alone hardly ever change which song wins, so 5 % of the slots (`KASSETTO_EXPLORE_SLOTS`) go to a
  random one of the 10 best eligible songs. Checked on the synthetic listener (8 seeds), estimating a deliberately
  bad ranker from the logs of the real one: 0.739 estimated vs 0.753 actual mean outcome (without the exploration
  slots: 0.791 vs 0.738, half the effect). Each estimate alone is noisy (ESS ~20 of 480), so it needs weeks of
  logs, and with a low ESS read only the direction.
- **Share it:** Settings → *Help improve the recommender*, or `python -m recsys.share`: the same numbers for
  everyone on the install, anonymised (`recsys/share.py` says exactly what is in it), as a GitHub issue you
  submit yourself. Real listening is the only honest test, so these reports decide what changes next.
- `python -m recsys.synth [--seeds 8]`: a synthetic listener with a hidden taste (900 songs; 3 of each genre's 10
  artists are left out of its history, to be discovered), run through the real loop with learning on and off,
  paired by seed. Besides picks finished, it reports artists per pick (variety) and new artists kept per pick, so
  a ranker that only plays favourites can't look good; `--check` (in CI) fails if learning makes picks clearly
  worse. Share of autoplay picks finished in the last third, 16 seeds × 60 sessions, learning on vs off:

  | | learning on | learning off | learning's effect |
  |---|---|---|---|
  | v0.1 (online logistic regression, sources take turns) | 50.3 % | 52.6 % | −2.4 ± 1.0 |
  | v0.2 (Bayesian pairwise, Thompson sampling, source as a feature) | 52.7 % | 50.6 % | +2.1 ± 1.0 |
  | v0.2 again, other random paths | 50.7 % | 50.1 % | +0.6 ± 1.4 |
  | + artists left to discover | 53.8 % | 54.1 % | −0.3 ± 1.5 |
  | + 5 % exploration slots (now) | 56.2 % | 54.1 % | +2.1 ± 1.6 |

  Honestly: learning's effect on picks finished is small (about +1 point on average, not always above the noise),
  while it consistently predicts outcomes better (AUC as served). The ceiling is low on this listener: ranking
  the same candidates by its true hidden taste (an oracle) finishes only ~4–5 points more than the hand-tuned
  weights, so better candidates matter more than better weights from here. New artists kept is under 1 % of picks
  either way: discovery is up to the candidate sources. Real listening data will tell more than the synthetic
  listener.
