<script setup lang="ts">
// The numbers come from evals/. assets/benchmark/render.py draws the README image from the same
// file; the text in both READMEs and docs/concepts/comparison.md repeats them.
import data from '../benchmarks.json'

interface Metric {
  name: string
  note: string
  values: number[]
  max: number
  show: (value: number) => string
  exact: (value: number, i: number) => string
}

const about: Record<string, { title: string; text: string }> = {
  real: { title: 'REAL', text: '100 everyday tasks on working copies of popular sites' },
  miniwob: { title: 'MiniWoB++', text: '34 small web tasks, three rounds each' },
}

const short = (v: number) => (v >= 1e6 ? `${(v / 1e6).toFixed(2)}M` : `${Math.round(v / 1000)}K`)

const suites = data.suites.map((s) => {
  const metrics: Metric[] = [
    {
      name: 'Tasks passed',
      note: 'Higher is better',
      values: s.passed.map((n) => (100 * n) / s.runs),
      max: 100,
      show: (v) => `${Math.round(v)}%`,
      exact: (_, i) => `${s.passed[i]} of ${s.runs}`,
    },
    {
      name: 'Steps',
      note: 'Mean, lower is better',
      values: s.steps,
      max: Math.max(...s.steps),
      show: (v) => v.toFixed(1),
      exact: (v) => `${v.toFixed(1)} steps`,
    },
    {
      name: 'Input tokens',
      note: 'Mean, lower is better',
      values: s.tokens,
      max: Math.max(...s.tokens),
      show: short,
      exact: (v) => `${v.toLocaleString('en-US')} tokens`,
    },
    {
      name: 'Cost',
      note: 'Mean, lower is better',
      values: s.cost,
      max: Math.max(...s.cost),
      show: (v) => `$${v.toFixed(4)}`,
      exact: (v) => `$${v.toFixed(4)}`,
    },
    {
      name: 'Time',
      note: 'Median, lower is better',
      values: s.seconds,
      max: Math.max(...s.seconds),
      show: (v) => (v < 60 ? `${v.toFixed(1)}s` : `${Math.round(v)}s`),
      exact: (v) => `${v.toFixed(1)} seconds`,
    },
  ]
  return { id: s.id, ...about[s.id], metrics }
})
</script>

<template>
  <div class="bench">
    <ul class="legend" aria-hidden="true">
      <li v-for="(name, i) in data.servers" :key="name" :class="`s${i}`"><i />{{ name }}</li>
    </ul>

    <section v-for="s in suites" :key="s.id" class="card">
      <header>
        <strong>{{ s.title }}</strong>
        <span>{{ s.text }}</span>
      </header>
      <div class="metrics">
        <figure v-for="m in s.metrics" :key="m.name">
          <figcaption>
            <strong>{{ m.name }}</strong>
            <span>{{ m.note }}</span>
          </figcaption>
          <ul class="plot">
            <li
              v-for="(v, i) in m.values"
              :key="data.servers[i]"
              :class="`s${i}`"
              tabindex="0"
              :aria-label="`${data.servers[i]}: ${m.exact(v, i)}`"
            >
              <span class="value">{{ m.show(v) }}</span>
              <span class="bar" :style="{ height: `calc((100% - 24px) * ${v / m.max})` }" />
              <span class="tip" aria-hidden="true"><b>{{ m.exact(v, i) }}</b> {{ data.servers[i] }}</span>
            </li>
          </ul>
        </figure>
      </div>
    </section>

    <p class="small">
      Per task, with cost at list price. Agent: OpenCode with DeepSeek V4.1 Flash, December 2026 to
      January 2027.
      <a href="https://github.com/agi-inc/agisdk">REAL</a>: one round on 100 of its 121 tasks (10
      were offline, and 11 had scoring we couldn't rely on). BrowserControl's lead over Playwright in
      tasks passed could be chance, and its mean time was the longest: 85s, against 74s and 73s. Six
      of the tasks could not be passed by any server.
      <a href="https://miniwob.farama.org/">MiniWoB++</a>: BrowserControl was improved using these
      same tasks and ran later than the other two, so times are approximate, and the differences in
      tasks passed could be chance.
      <a href="https://github.com/adityasasidhar/browsercontrol/tree/main/evals">Run it yourself</a>.
    </p>
  </div>
</template>

<style scoped>
.bench {
  --s0: var(--bc-accent);
  --s1: #8d929c;
  --s2: #cbced5;
  container-type: inline-size;
  margin: 32px 0 0;
}
.dark .bench {
  --s1: #a2a7b1;
  --s2: #565b65;
}
.bench ul {
  list-style: none;
  margin: 0;
  padding: 0;
}
.bench li {
  margin: 0;
}
.s0 {
  --fill: var(--s0);
}
.s1 {
  --fill: var(--s1);
}
.s2 {
  --fill: var(--s2);
}
.bench .legend {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 22px;
  margin-bottom: 14px;
  font-size: 14px;
  color: var(--vp-c-text-2);
}
.legend li {
  display: flex;
  align-items: center;
  gap: 8px;
}
.legend i {
  width: 12px;
  height: 12px;
  border-radius: 3px;
  background: var(--fill);
}
.legend .s0 {
  font-weight: 640;
  color: var(--vp-c-text-1);
}
.card {
  border: 1px solid var(--bc-line);
  border-radius: 12px;
  padding: 22px 24px 24px;
}
.card + .card {
  margin-top: 16px;
}
header strong {
  margin-right: 10px;
  font-size: 1.15rem;
  font-weight: 640;
  letter-spacing: -0.015em;
  color: var(--vp-c-text-1);
}
header span,
figcaption span {
  font-size: 13px;
  color: var(--vp-c-text-2);
}
.metrics {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 28px 32px;
  margin-top: 20px;
}
figure {
  margin: 0;
}
figcaption {
  margin: 0;
  text-align: left;
  line-height: 1.45;
}
figcaption strong {
  display: block;
  font-size: 14.5px;
  font-weight: 620;
  color: var(--vp-c-text-1);
}
.bench .plot {
  display: flex;
  gap: 6px;
  height: 190px;
  margin-top: 14px;
  border-bottom: 1px solid var(--bc-line-strong);
}
.plot li {
  position: relative;
  flex: 1 1 0;
  min-width: 0;
  display: flex;
  flex-direction: column;
  justify-content: flex-end;
  align-items: center;
}
.value {
  height: 24px;
  font-size: 12.5px;
  line-height: 20px;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
  color: var(--vp-c-text-2);
}
.s0 .value {
  font-weight: 680;
  color: var(--vp-c-text-1);
}
.bar {
  width: 100%;
  max-width: 52px;
  border-radius: 4px 4px 0 0;
  background: var(--fill);
  transition: background-color 0.15s;
}
.plot li:hover .bar,
.plot li:focus-visible .bar {
  background: color-mix(in srgb, var(--fill) 82%, var(--vp-c-text-1));
}
.plot li:focus-visible {
  outline: 2px solid var(--bc-accent);
  outline-offset: 2px;
}
.tip {
  position: absolute;
  z-index: 2;
  bottom: 12px;
  left: 50%;
  transform: translateX(-50%);
  padding: 6px 11px;
  border: 1px solid var(--bc-line-strong);
  border-radius: 8px;
  background: var(--vp-c-bg-elv);
  box-shadow: var(--bc-shadow);
  font-size: 12.5px;
  white-space: nowrap;
  color: var(--vp-c-text-2);
  opacity: 0;
  visibility: hidden;
  pointer-events: none;
}
.tip b {
  font-weight: 640;
  color: var(--vp-c-text-1);
}
.plot li:hover .tip,
.plot li:focus-visible .tip {
  opacity: 1;
  visibility: visible;
}
.small {
  max-width: 860px;
  margin: 18px 0 0;
  font-size: 13px;
  line-height: 1.6;
  color: var(--vp-c-text-2);
}
.small a {
  color: inherit;
  text-decoration: underline;
  text-underline-offset: 2px;
}

/* By the space the chart has: the docs column is narrower than the home page. */
@container (max-width: 860px) {
  .metrics {
    grid-template-columns: repeat(6, minmax(0, 1fr));
  }
  figure {
    grid-column: span 2;
  }
  figure:nth-child(n + 4) {
    grid-column: span 3;
  }
  .bench .plot {
    height: 160px;
  }
}
@container (max-width: 560px) {
  .card {
    padding: 18px 16px 20px;
  }
  header span {
    display: block;
  }
  .metrics {
    gap: 24px 18px;
  }
  figure,
  figure:nth-child(n + 4) {
    grid-column: span 3;
  }
  figure:first-child {
    grid-column: span 6;
  }
}
</style>
