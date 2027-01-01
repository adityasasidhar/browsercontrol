<script setup lang="ts">
import { withBase } from 'vitepress'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue'
import { tabKeyTarget } from '../../tabs'
import trip from './demos/trip.json'
import route from './demos/route.json'
import data from './demos/data.json'
import sketch from './demos/sketch.json'
import phone from './demos/phone.json'

// Recorded with assets/demo/record.py and rendered with assets/demo/render.py --web.
// The video is only the page; the window and its address bar are drawn here from the timeline.
interface Demo {
  id: string
  label: string
  task: string
  alt: string
  timeline: {
    duration: number
    steps: { act: number; played: number; speed: number; url: string }[]
    output: { at: number; total: number; rows: Record<string, string>[] } | null
  }
}

const demos: Demo[] = [
  {
    id: 'trip',
    label: 'Plan a trip',
    task: 'Find a train from Amsterdam to Maastricht.',
    alt: 'On ns.nl, the agent rejects the cookie banner, types Amsterdam Centraal and Maastricht into numbered fields, picks each station from the suggestions, and gets the departures',
    timeline: trip,
  },
  {
    id: 'route',
    label: 'Map a route',
    task: 'Walk me from the Eiffel Tower to the Louvre.',
    alt: 'On openstreetmap.org, the agent switches to walking directions, types the Eiffel Tower and the Louvre, and gets a route along the Seine with turn-by-turn steps',
    timeline: route,
  },
  {
    id: 'data',
    label: 'Pull data',
    task: 'List the world\'s tallest buildings.',
    alt: 'On Wikipedia, the agent searches for the list of tallest buildings, scrolls to the table with find, and extracts its rows',
    timeline: data,
  },
  {
    id: 'sketch',
    label: 'Draw',
    task: 'Sketch an agent talking to a browser.',
    alt: 'On excalidraw.com, the agent drags out a box labelled Agent and an ellipse labelled Browser on the canvas, then draws an arrow between them',
    timeline: sketch,
  },
  {
    id: 'phone',
    label: 'Check mobile',
    task: 'Test the Vue.js menu on a phone in dark mode.',
    alt: 'On vuejs.org, the agent emulates an iPhone 15, opens the mobile menu, and switches the page to dark mode',
    timeline: phone,
  },
]

// The recordings play a little faster than they were rendered. Everything around the video
// follows its clock, so only the speed shown for a fast-forwarded wait has to account for it.
const RATE = 1.2

const uid = useId()
const index = ref(0)
const time = ref(0)
const playing = ref(false)
const video = ref<HTMLVideoElement>()
const tabsEl = ref<HTMLElement>()
const root = ref<HTMLElement>()

// Demos follow one another until the visitor picks one; that one then repeats.
let picked = false
// Playing is what the visitor wants; off-screen or in a hidden tab, the video waits.
let wanted = false
let visible = true
let raf = 0
let observer: IntersectionObserver | undefined

const demo = computed(() => demos[index.value])
// The last call that has started: its address, and how far its wait was sped up.
const step = computed(
  () => demo.value.timeline.steps.findLast((s) => s.act <= time.value) ?? demo.value.timeline.steps[0],
)
const speed = computed(() => {
  const times = Math.round(step.value.speed * RATE)
  return times >= 2 && time.value < step.value.played ? times : 0
})
const output = computed(() => {
  const out = demo.value.timeline.output
  return out && time.value >= out.at ? out : null
})
const progress = computed(() => Math.min(1, time.value / demo.value.timeline.duration))

function sync() {
  const el = video.value
  if (el) el.playbackRate = el.defaultPlaybackRate = RATE
  if (el && visible && wanted) el.play().catch(() => (playing.value = false))
  else el?.pause()
}

function tick() {
  time.value = video.value?.currentTime ?? 0
  raf = requestAnimationFrame(tick)
}

// A replaced <video> still reports its pause after the next one has started: ignore it.
const isCurrent = (e: Event) => e.target === video.value

function onPlay(e: Event) {
  if (!isCurrent(e)) return
  playing.value = true
  cancelAnimationFrame(raf)
  tick()
}

function onPause(e: Event) {
  if (!isCurrent(e)) return
  playing.value = false
  cancelAnimationFrame(raf)
}

function toggle() {
  wanted = !playing.value
  sync()
}

function onEnded(e: Event) {
  if (!isCurrent(e)) return
  if (!picked) return show((index.value + 1) % demos.length)
  if (video.value) video.value.currentTime = 0
  sync()
}

function show(i: number) {
  index.value = i
  time.value = 0
}

function pick(i: number) {
  picked = true
  wanted = true
  if (i !== index.value) return show(i)
  if (video.value) video.value.currentTime = 0
  sync()
}

function onTabKey(e: KeyboardEvent) {
  const next = tabKeyTarget(e)
  if (next !== null) pick(next)
}

watch(index, async () => {
  await nextTick() // a new <video> for the new demo
  sync()
  // On a narrow screen the tabs scroll sideways; move only them, never the page.
  const tabs = tabsEl.value
  const tab = tabs?.querySelector<HTMLElement>('[aria-selected="true"]')
  if (tabs && tab) tabs.scrollTo({ left: tab.offsetLeft - (tabs.clientWidth - tab.offsetWidth) / 2, behavior: 'smooth' })
})

onMounted(() => {
  wanted = !matchMedia('(prefers-reduced-motion: reduce)').matches
  observer = new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting
    sync()
  })
  if (root.value) observer.observe(root.value)
})

onBeforeUnmount(() => {
  cancelAnimationFrame(raf)
  observer?.disconnect()
})
</script>

<template>
  <div ref="root" class="demos vp-raw">
    <div ref="tabsEl" class="tabs" role="tablist" aria-label="Recorded tasks">
      <button
        v-for="(d, i) in demos"
        :id="`${uid}-tab-${d.id}`"
        :key="d.id"
        role="tab"
        :aria-selected="index === i"
        :aria-controls="`${uid}-panel`"
        :tabindex="index === i ? 0 : -1"
        @click="pick(i)"
        @keydown="onTabKey"
      >
        {{ d.label }}
        <i class="progress" aria-hidden="true" :style="{ transform: `scaleX(${index === i ? progress : 0})` }" />
      </button>
    </div>

    <div :id="`${uid}-panel`" role="tabpanel" :aria-labelledby="`${uid}-tab-${demo.id}`">
      <p class="task">{{ demo.task }}</p>
      <div class="win">
        <div class="bar">
          <span class="dots" aria-hidden="true"><i /><i /><i /></span>
          <span class="url">{{ step.url }}</span>
          <span v-if="speed" class="speed">{{ speed }}× speed</span>
          <button class="toggle" :aria-label="playing ? 'Pause the recording' : 'Play the recording'" @click="toggle">
            <svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true">
              <path v-if="playing" d="M7 5h3.5v14H7zM13.5 5H17v14h-3.5z" fill="currentColor" />
              <path v-else d="M8 5l11 7-11 7z" fill="currentColor" />
            </svg>
          </button>
        </div>
        <div class="screen">
          <video
            :key="demo.id"
            ref="video"
            :src="withBase(`/demos/${demo.id}.webm`)"
            :poster="withBase(`/demos/${demo.id}.webp`)"
            :aria-label="`Recording: ${demo.alt}`"
            width="1280"
            height="800"
            muted
            playsinline
            preload="auto"
            @play="onPlay"
            @pause="onPause"
            @ended="onEnded"
          />
          <Transition name="output">
            <div v-if="output" class="output">
              <table>
                <thead>
                  <tr><th v-for="(_, key) in output.rows[0]" :key="key">{{ key }}</th></tr>
                </thead>
                <tbody>
                  <tr v-for="row in output.rows" :key="row.name"><td v-for="(cell, key) in row" :key="key">{{ cell }}</td></tr>
                </tbody>
              </table>
              <p>and {{ output.total - output.rows.length }} more rows</p>
            </div>
          </Transition>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.demos {
  min-width: 0;
  container-type: inline-size;
}
.tabs {
  position: relative;
  display: flex;
  gap: 4px;
  overflow-x: auto;
  scrollbar-width: none;
}
.tabs::-webkit-scrollbar {
  display: none;
}
.tabs button {
  position: relative;
  flex: 1 0 auto;
  padding: 8px 10px 10px;
  font-size: 13.5px;
  font-weight: 550;
  color: var(--vp-c-text-2);
  white-space: nowrap;
  border-bottom: 2px solid var(--bc-line);
  transition: color 0.15s;
}
.tabs button:hover,
.tabs button[aria-selected='true'] {
  color: var(--vp-c-text-1);
}
.tabs button:focus-visible {
  outline: 2px solid var(--bc-accent);
  outline-offset: -2px;
  border-radius: 6px;
}
.progress {
  position: absolute;
  inset: auto 0 -2px;
  height: 2px;
  background: var(--bc-accent);
  transform-origin: left;
}
.task {
  margin: 14px 2px 12px;
  font-size: 15px;
  line-height: 1.5;
  color: var(--vp-c-text-1);
}
.win {
  border: 1px solid var(--bc-line-strong);
  border-radius: 12px;
  background: var(--vp-c-bg);
  overflow: hidden;
}
.bar {
  display: flex;
  align-items: center;
  gap: 12px;
  height: 38px;
  padding: 0 12px;
  font-size: 13px;
  background: var(--bc-surface);
  border-bottom: 1px solid var(--bc-line);
}
.dots {
  display: flex;
  gap: 6px;
}
.dots i {
  width: 9px;
  height: 9px;
  border-radius: 50%;
  background: var(--bc-line-strong);
}
.url {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--vp-c-text-2);
}
.speed {
  color: var(--bc-accent);
  white-space: nowrap;
}
.screen {
  position: relative;
  aspect-ratio: 1280 / 800;
  overflow: hidden;
}
.screen video {
  display: block;
  width: 100%;
  height: 100%;
}
.output {
  position: absolute;
  inset: auto 0 0;
  padding: 2cqw 3cqw;
  font-size: clamp(10px, 2.3cqw, 14px);
  line-height: 1.4;
  color: var(--vp-c-text-1);
  background: var(--vp-c-bg);
  border-top: 1px solid var(--bc-line-strong);
}
.output table {
  width: 100%;
  border-collapse: collapse;
}
.output th,
.output td {
  padding: 0.45em 0.8em 0.45em 0;
  text-align: left;
  border-bottom: 1px solid var(--bc-line);
}
.output th {
  font-weight: 620;
  text-transform: capitalize;
}
.output td {
  font-variant-numeric: tabular-nums;
}
.output p {
  margin: 0.7em 0 0;
  color: var(--vp-c-text-3);
}
.output-enter-active {
  transition: transform 0.35s var(--bc-ease);
}
.output-enter-from {
  transform: translateY(100%);
}
.toggle {
  display: grid;
  place-items: center;
  flex: none;
  width: 28px;
  height: 28px;
  margin-right: -6px;
  border-radius: 6px;
  color: var(--vp-c-text-2);
}
.toggle:hover {
  color: var(--vp-c-text-1);
  background: var(--bc-line);
}
.toggle:focus-visible {
  outline: 2px solid var(--bc-accent);
}
@media (prefers-reduced-motion: reduce) {
  .output-enter-active {
    transition: none;
  }
}
</style>
