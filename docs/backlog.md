# Backlog

Issues to file on GitHub (each section is one issue, ready to paste).

## Recommender: better candidates, and check the ranker on real listening

*Labels: recommender. Follows the ranker rework of 2026-11-26 (Bayesian pairwise ranking, Thompson sampling, the
source as a feature; `docs/recommender.md`).*

Where it stands on the synthetic listener (`python -m recsys.synth`, 900 songs, 16 seeds × 60 sessions): learning
now helps, +2.1 ± 1.0 points of autoplay picks finished (the first version's online logistic regression lost
2.4 ± 1.0), and as Kassetto runs it is +2.5 ± 1.4 over the first version. Two things learned on the way:

- **The ceiling is in the candidates, not the weights.** Ranking the same candidates by the listener's true hidden
  taste (an oracle) finishes only ~4–5 points more than the hand-tuned weights, whatever the radio noise or the
  listener's decisiveness. With the old 240-song catalogue the listener tired of every good song and nothing could
  help (that is why the first numbers looked like noise: they were). Next gains come from what gets *into* the
  pool: more and better sources, deeper radios, a retrieval step on the sound embeddings (two-tower style: your
  taste vector vs every fingerprinted song), co-listening from ListenBrainz.
- **Sources taking turns had value of its own.** With learning off, the old per-slot source draw finished 2.0 ±
  1.3 points more than best-score-first; a hybrid (draw among sources with a song near the best) had the best
  control (53.8 %) but then learning hurt it (−2.3 ± 1.2: the draw overrides what the model learned). Worth
  another look: diversity as an explicit objective (MMR / DPP on the sound vectors) instead of source turns.

To do:
- run `python -m recsys.evaluate` on a real install for a few weeks: "AUC as served" before vs after the rework,
  the fitted weights and their uncertainty;
- `KASSETTO_EXPLORE` (Thompson draw scale, default 0.3): full-scale draws (1.0) cost ~3 points on the synthetic
  listener; check on real data;
- a CI check on `recsys.synth` (a short run that fails if learning stops helping), once it is fast enough.

## Sign-in: OpenID Connect (Authelia, Authentik, Keycloak, Pocket ID…) without a forward-auth proxy

*Labels: enhancement, sign-in. Not scheduled: proxy mode with forward auth (`docs/sign-in.md`) covers browsers
today, also behind a VPS / WireGuard front door. Do it together with the phone / desktop apps, which can't use a
proxy's cookie login.*

A third mode, `KASSETTO_AUTH=oidc`: Kassetto sends people to the provider itself and keeps its own sessions.
`none` and `proxy` stay as they are.

**Design**
- Authorization code + PKCE, Kassetto as a confidential client. `GET /auth/login?next=/…` (state, nonce and the
  PKCE verifier in a short-lived signed cookie), `GET /auth/callback` (check state; exchange the code; validate the
  ID token: signature against the provider's JWKS, refetched on an unknown key; issuer, audience, expiry with
  small skew, nonce; then the session; `next` only as a relative path), `POST /auth/logout` (and the provider's
  end-session endpoint when it has one). Endpoints from `.well-known/openid-configuration`, cached.
- Sessions in the database: `sessions(id_hash, user, created, last_seen, expires, agent)`, only the hash stored;
  cookie `kassetto_session`, HttpOnly, Secure, SameSite=Lax, 30-day sliding expiry. No refresh tokens for the
  browser (the provider's SSO signs people back in). Settings lists signed-in devices, "sign out everywhere".
- Who is who: the username from a claim (default `preferred_username`, checked against `auth.USER_RE`), the
  display name from `name`; people registered on first login as in proxy mode; optional group allow-list; the
  owner stays `KASSETTO_OWNER`. Authelia's `preferred_username` equals its `Remote-User`, so switching from
  `proxy` keeps everyone's data.
- Requests: `auth.identify()` reads the session; without one a page load redirects to `/auth/login`, `/api/*`
  answers 401 (`api.ts` already reloads on 401). Changing requests (POST/PUT/DELETE) must carry this site's
  `Origin`. `/auth/*` in `auth.OPEN_PATHS`. `X-Forwarded-Proto` / `Host` trusted only from
  `KASSETTO_TRUSTED_PROXIES`. The service worker never caches `/auth/*`; Settings gets "Sign out".
- Settings (environment, neutral defaults; start refuses without the required ones): `KASSETTO_OIDC_ISSUER`,
  `KASSETTO_OIDC_CLIENT_ID`, `KASSETTO_OIDC_CLIENT_SECRET` (or `_FILE`), `KASSETTO_PUBLIC_URL`; optional
  `KASSETTO_OIDC_SCOPES` (`openid profile email groups`), `KASSETTO_OIDC_USER_CLAIM`, `KASSETTO_OIDC_GROUPS`.
- Unchanged: the speaker's audio port (token URLs), Cast, the embed service's `/fetch`.
- Library: PyJWT with `cryptography` for the tokens; HTTP with the app's aiohttp client.

**Tests**
- Unit, against a fake provider (in-process aiohttp server, its own RSA key): login works; wrong state / nonce /
  audience / issuer, expired token rejected; key rotation; group denied; `next` can't leave the site; Origin
  check; logout; session expiry.
- CI end to end: an Authelia container with a test user and an OIDC client, the whole flow scripted.

**Docs:** `docs/sign-in.md`: an Authelia client that works (`redirect_uris: https://music.example.com/auth/callback`,
`pkce_challenge_method: S256`, `token_endpoint_auth_method: client_secret_basic`, `authorization_policy: two_factor`);
notes for Authentik, Keycloak, Pocket ID; switching from `proxy` without losing anyone's data.

**Phases**
1. Browser login (the design above) with the unit tests (~400-500 lines, mostly tests).
2. Docs and the Authelia end-to-end test in CI.
3. App sign-in (device pairing): the app opens `/auth/login?device=…` in the system browser; after the login
   Kassetto issues its own app token (stored hashed, `Authorization: Bearer …`, revocable in Settings). Apps never
   handle the provider's tokens, and the same works in `proxy` mode.
4. Optional: back-channel logout; the owner by group.

**To decide:** sessions in the database (revocable; recommended) or a signed cookie; the owner by username or by
group.

**Done when** a fresh install with only the OIDC settings signs people in through Authelia, keeps them signed in
across restarts, signs them out, and the CI end-to-end test passes.
