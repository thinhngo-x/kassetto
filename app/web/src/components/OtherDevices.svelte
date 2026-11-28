<!-- Your other devices (Home): what one plays right now ("Play here" takes it over at the same second and pauses it
     there; "Pause there"), or what one played last ("Continue here"). Only your own devices, from /api/devices,
     plus the Cast speaker while something plays there (reported by the server; "Play here" stops it). -->
<script lang="ts">
  import Art from './Art.svelte'
  import Icon from './Icon.svelte'
  import { get, post } from '../lib/api'
  import type { Device } from '../lib/devices'
  import { player } from '../lib/player.svelte'

  const RECENT_DAYS = 3
  let devices = $state<Device[]>([])
  let now = $state(Date.now())

  async function load() {
    try { devices = await get<Device[]>(`/api/devices?self=${encodeURIComponent(player.deviceId)}`, 0) } catch { /* keep */ }
    now = Date.now()
  }
  $effect(() => {
    load()
    const t = window.setInterval(() => { if (!document.hidden) load() }, 30_000)
    const vis = () => { if (!document.hidden) load() }
    document.addEventListener('visibilitychange', vis)
    return () => { clearInterval(t); document.removeEventListener('visibilitychange', vis) }
  })

  // playing now first; then what was played lately, unless it's what plays here
  let shown = $derived.by(() => {
    const mine = devices.filter((d) => !(d.kind === 'speaker' && player.nest))   // casting here: the player shows it
    const live = mine.filter((d) => d.live)
    const recent = mine.filter((d) => !d.live && now / 1000 - d.ts < RECENT_DAYS * 86400
                                     && d.song.videoId !== player.current?.videoId)
    return [...live, ...recent.slice(0, Math.max(0, 2 - live.length))]
  })

  const fmt = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`
  function ago(ts: number) {
    const m = Math.max(1, Math.round((now / 1000 - ts) / 60))
    return m < 60 ? `${m} min ago` : m < 48 * 60 ? `${Math.round(m / 60)} h ago` : `${Math.round(m / 1440)} days ago`
  }
  async function pauseThere(d: Device) {
    await post(d.kind === 'speaker' ? '/api/nest/pause' : `/api/device/${encodeURIComponent(d.id)}/pause`).catch(() => {})
    d.live = false
  }
  async function here(d: Device) {
    await player.continueFrom(d)
    devices = devices.filter((x) => x.id !== d.id)
  }
</script>

{#each shown as d (d.id)}
  <div class="dev" class:live={d.live}>
    <Art src={d.song.thumb} size={56} />
    <div class="txt">
      <small>{#if d.kind === 'speaker'}<Icon name="speaker" size={14} />
               {d.live ? 'Playing' : 'Paused'} on {d.name}{#if d.by} · started by {d.by}{/if}
             {:else if d.live}<Icon name="play" size={14} /> Playing on {d.name}
             {:else}On {d.name} · {ago(d.ts)}{/if}</small>
      <b class="ellipsis">{d.song.title}</b>
      <span class="ellipsis">{d.song.artist}{d.pos > 1 ? ` · ${fmt(d.pos)}${d.dur ? ` / ${fmt(d.dur)}` : ''}` : ''}</span>
    </div>
    <div class="act">
      <button class="pill" onclick={() => here(d)}>{d.live ? 'Play here' : 'Continue here'}</button>
      {#if d.live}<button class="pill ghost" onclick={() => pauseThere(d)}>Pause there</button>{/if}
    </div>
  </div>
{/each}

<style>
  /* picture + text, the buttons beside them on wide screens and in a row below on phones */
  .dev { display: grid; grid-template-columns: 56px minmax(0, 1fr) auto; align-items: center; gap: 10px 12px;
         padding: 10px 12px; margin: 0 0 10px; border-radius: 12px; background: var(--surface); }
  .dev.live { box-shadow: inset 0 0 0 1px var(--accent); }
  .txt { display: flex; flex-direction: column; min-width: 0; gap: 1px; }
  .txt small { color: var(--accent); font-weight: 650; font-size: 12px; white-space: nowrap; overflow: hidden;
               text-overflow: ellipsis; }
  .txt small :global(svg) { vertical-align: -2px; margin-right: 3px; }
  .dev:not(.live) .txt small { color: var(--muted); }
  .txt span { color: var(--muted); font-size: 13px; }
  .act { display: flex; gap: 6px; justify-content: flex-end; }
  .act .pill { height: 34px; padding: 0 14px; font-size: 14px; justify-content: center; }
  @media (max-width: 560px) {
    .act { grid-column: 1 / -1; }
    .act .pill { flex: 1; }
  }
</style>
