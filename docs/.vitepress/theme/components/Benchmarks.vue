<script setup lang="ts">
// Numbers from evals/ (core suite, three rounds). Also in README.md, README.es-ES.md and
// assets/benchmark/render.py: change them together.
const servers = ['BrowserControl', 'Playwright MCP', 'Chrome DevTools MCP']

interface Metric {
  name: string
  note: string
  values: number[]
  max: number
  show: (value: number) => string
  exact: string[]
}

const usd = (v: number) => `$${v.toFixed(4)}`

const metrics: Metric[] = [
  {
    name: 'Tasks passed',
    note: 'Higher is better',
    values: [98.0, 95.1, 91.2],
    max: 100,
    show: (v) => `${v.toFixed(1)}%`,
    exact: ['100 of 102', '97 of 102', '93 of 102'],
  },
  {
    name: 'Steps per task',
    note: 'Mean, lower is better',
    values: [6.7, 10.5, 11.0],
    max: 11,
    show: (v) => v.toFixed(1),
    exact: ['6.7 steps', '10.5 steps', '11.0 steps'],
  },
  {
    name: 'Time per task',
    note: 'Median, lower is better',
    values: [14.4, 21.0, 23.2],
    max: 23.2,
    show: (v) => `${v.toFixed(1)}s`,
    exact: ['14.4 seconds', '21.0 seconds', '23.2 seconds'],
  },
  {
    name: 'Input tokens per task',
    note: 'Mean, lower is better',
    values: [69103, 90623, 153107],
    max: 153107,
    show: (v) => `${(v / 1000).toFixed(1)}K`,
    exact: ['69,103 tokens', '90,623 tokens', '153,107 tokens'],
  },
  {
    name: 'Cost per task',
    note: 'Mean at list price, lower is better',
    values: [0.0023, 0.0024, 0.0036],
    max: 0.0036,
    show: usd,
    exact: ['$0.0023', '$0.0024', '$0.0036'],
  },
]
</script>

<template>
  <div class="bench">
    <div class="card">
      <figure v-for="m in metrics" :key="m.name" class="metric">
        <figcaption>
          <strong>{{ m.name }}</strong>
          <span>{{ m.note }}</span>
        </figcaption>
        <ul>
          <li
            v-for="(v, i) in m.values"
            :key="servers[i]"
            :class="{ own: i === 0 }"
            tabindex="0"
            :aria-label="`${servers[i]}: ${m.exact[i]}`"
          >
            <span class="who">{{ servers[i].replace(' MCP', '') }}</span>
            <span class="track">
              <span class="bar" :style="{ width: `calc((100% - 72px) * ${v / m.max})` }" />
              <span class="value">{{ m.show(v) }}</span>
              <span class="tip" aria-hidden="true"><b>{{ m.exact[i] }}</b> {{ servers[i] }}</span>
            </span>
          </li>
        </ul>
      </figure>
    </div>

    <p class="small">
      34 <a href="https://miniwob.farama.org/">MiniWoB++</a> tasks, three rounds per server, December
      2026. Agent: OpenCode with DeepSeek V4.1 Flash. BrowserControl was improved using these same
      tasks and ran later than the other two, so times are approximate. The differences in tasks
      passed are small enough to be chance, and MiniWoB++ pages are much smaller than most real
      sites. <a href="https://github.com/adityasasidhar/browsercontrol/tree/main/evals">Run it yourself</a>.
    </p>
  </div>
</template>

<style scoped>
.bench {
  container-type: inline-size;
  margin: 36px 0 0;
}
.card {
  border: 1px solid var(--bc-line);
  border-radius: 12px;
}
.metric {
  display: grid;
  grid-template-columns: minmax(180px, 0.32fr) 1fr;
  gap: 8px 32px;
  align-items: center;
  margin: 0;
  padding: 20px 24px;
}
.metric + .metric {
  border-top: 1px solid var(--bc-line);
}
figcaption {
  margin: 0;
  text-align: left;
}
figcaption strong {
  display: block;
  font-size: 1.05rem;
  font-weight: 620;
  letter-spacing: -0.015em;
  color: var(--vp-c-text-1);
}
figcaption span {
  font-size: 13px;
  color: var(--vp-c-text-2);
}
.metric ul {
  list-style: none;
  margin: 0;
  padding: 0;
}
.metric li {
  --fill: var(--vp-c-gray-3);
  display: grid;
  grid-template-columns: 122px minmax(0, 1fr);
  align-items: center;
  margin: 0;
  padding: 4px 0;
  border-radius: 6px;
  font-size: 13.5px;
  line-height: 20px;
  color: var(--vp-c-text-2);
}
.dark .metric li:not(.own) {
  --fill: var(--vp-c-gray-2);
}
.metric .own {
  --fill: var(--bc-accent);
  font-weight: 640;
  color: var(--vp-c-text-1);
}
.track {
  position: relative;
  display: flex;
  align-items: center;
  gap: 10px;
}
.bar {
  flex: none;
  height: 18px;
  border-radius: 0 4px 4px 0;
  background: var(--fill);
  transition: background-color 0.15s;
}
.metric li:hover .bar,
.metric li:focus-visible .bar {
  background: color-mix(in srgb, var(--fill) 82%, var(--vp-c-text-1));
}
.metric li:focus-visible {
  outline: 2px solid var(--bc-accent);
  outline-offset: 2px;
}
.tip {
  position: absolute;
  z-index: 2;
  bottom: calc(100% + 6px);
  left: 0;
  padding: 6px 11px;
  border: 1px solid var(--bc-line-strong);
  border-radius: 8px;
  background: var(--vp-c-bg-elv);
  box-shadow: var(--bc-shadow);
  font-size: 12.5px;
  font-weight: 400;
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
.metric li:hover .tip,
.metric li:focus-visible .tip {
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
@container (max-width: 640px) {
  .metric {
    grid-template-columns: minmax(0, 1fr);
    padding: 18px;
  }
  .metric li {
    grid-template-columns: 112px minmax(0, 1fr);
    font-size: 13px;
  }
}
</style>
