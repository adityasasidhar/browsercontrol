<script setup lang="ts">
import { withBase } from 'vitepress'
import { ref } from 'vue'
import { tabKeyTarget } from '../../tabs'
import { data } from '../../tools.data'

const SITE = 'https://adityasasidhar.github.io/browsercontrol'

const shows = [
  {
    file: 'llms.txt',
    cmd: `curl ${SITE}/llms.txt`,
    out: [
      '# BrowserControl',
      '> A local MCP server for browser automation…',
      '- **Element IDs stay with their elements.**',
      '  Numbering restarts on a new page.',
      '## Get started',
      '- [Quickstart](…/guide/quickstart.md)',
    ],
  },
  {
    file: 'tools.json',
    cmd: `curl -s ${SITE}/tools.json | jq '.tools[] | select(.name == "click")'`,
    out: [
      '{',
      '  "name": "click",',
      '  "category": "Interaction",',
      '  "signature": "click(element_id: int)",',
      '  "returns": "text + screenshot",',
      '}',
    ],
  },
  {
    file: 'any page as .md',
    cmd: `curl ${SITE}/concepts/set-of-marks.md`,
    out: [
      '# Set of Marks',
      '',
      'An element keeps its number for as long',
      'as it stays on the page. Numbering restarts',
      'on a new page…',
      '',
    ],
  },
]

const index = ref(0)

function pick(i: number) {
  index.value = i
}

function onTabKey(e: KeyboardEvent) {
  const next = tabKeyTarget(e)
  if (next !== null) pick(next)
}

const items = [
  { title: 'llms.txt', body: 'A map of every page with a one-line summary, plus the two rules that matter most.', href: '/llms.txt' },
  { title: 'llms-full.txt', body: 'The entire documentation in one file, ready to drop into a context window.', href: '/llms-full.txt' },
  { title: 'Every page as Markdown', body: 'Add .md to any URL. Each page also has Copy page and Open in Claude buttons.', href: '/guide/quickstart.md' },
  { title: 'tools.json', body: `All ${data.count} tools with signatures and parameters, generated from the server itself.`, href: '/tools.json' },
  { title: 'Agent skill', body: 'An operating playbook that loads only when the agent drives a browser.', href: '/guide/agent-skill' },
]
</script>

<template>
  <section class="agents">
    <div class="agents-copy">
      <p class="eyebrow">For agents and humans</p>
      <h2 class="title">Docs your agent <em>can read too.</em></h2>
      <p class="lede">
        Everything here is published twice: as pages for you, and as plain text and JSON for the
        model doing the work.
      </p>
      <ul class="items">
        <li v-for="it in items" :key="it.title">
          <a :href="withBase(it.href)" :target="it.href.includes('.') ? '_blank' : undefined">
            <strong>{{ it.title }}</strong>
            <span>{{ it.body }}</span>
          </a>
        </li>
      </ul>
    </div>

    <div class="term">
      <div class="term-tabs" role="tablist" aria-label="Machine-readable files">
        <button
          v-for="(s, i) in shows"
          :key="s.file"
          role="tab"
          :aria-selected="index === i"
          :tabindex="index === i ? 0 : -1"
          :class="{ active: index === i }"
          @click="pick(i)"
          @keydown="onTabKey"
        >
          {{ s.file }}
        </button>
      </div>
      <pre class="term-body"><code><span class="prompt">$</span> {{ shows[index].cmd }}
<template v-for="(line, i) in shows[index].out" :key="`${index}-${i}`"><span class="out" :class="{ head: line.startsWith('#') || line.startsWith('{') || line.startsWith('}') }">{{ line }}
</span></template></code></pre>
    </div>
  </section>
</template>

<style scoped>
.agents {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1.05fr);
  gap: clamp(32px, 5vw, 72px);
  align-items: center;
  padding: clamp(64px, 9vw, 112px) 0 0;
}
.eyebrow {
  font-family: var(--vp-font-family-mono);
  font-size: 12.5px;
  font-weight: 500;
  letter-spacing: 0;
  color: var(--bc-accent);
  margin: 0 0 12px;
}
.title {
  font-size: clamp(1.85rem, 1.35rem + 2.2vw, 2.9rem);
  line-height: 1.1;
  letter-spacing: -0.032em;
  font-weight: 630;
  color: var(--bc-ink);
  margin: 0;
}
.title em {
  font-style: normal;
  color: var(--bc-accent);
}
.lede {
  margin: 16px 0 0;
  font-size: 1.05rem;
  line-height: 1.65;
  color: var(--vp-c-text-2);
}
.items {
  list-style: none;
  padding: 0;
  margin: 24px 0 0;
  border-top: 1px solid var(--bc-line);
}
.items li {
  border-bottom: 1px solid var(--bc-line);
}
.items a {
  display: grid;
  grid-template-columns: 170px 1fr;
  gap: 16px;
  padding: 11px 4px;
  color: inherit;
  transition: background-color 0.12s;
}
.items a:hover {
  background: var(--bc-accent-soft);
}
.items strong {
  font-family: var(--vp-font-family-mono);
  font-size: 13px;
  font-weight: 600;
  color: var(--vp-c-text-1);
}
.items span {
  font-size: 13.5px;
  line-height: 1.55;
  color: var(--vp-c-text-2);
}
.agents > * {
  min-width: 0;
}
.term {
  border: 1px solid var(--bc-line);
  border-radius: 12px;
  background: var(--vp-code-block-bg);
  overflow: hidden;
}
.term-tabs {
  display: flex;
  gap: 4px;
  padding: 7px;
  border-bottom: 1px solid var(--bc-line);
  background: var(--vp-c-bg-alt);
  overflow-x: auto;
}
.term-tabs button {
  padding: 4px 10px;
  border-radius: 6px;
  font-family: var(--vp-font-family-mono);
  font-size: 12px;
  color: var(--vp-c-text-3);
  white-space: nowrap;
  transition:
    color 0.12s,
    background-color 0.12s;
}
.term-tabs button:hover {
  color: var(--vp-c-text-1);
}
.term-tabs button.active {
  color: var(--bc-accent);
  background: var(--vp-c-bg);
  box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--bc-accent) 30%, transparent);
}
.term-body {
  margin: 0;
  padding: 16px 18px;
  min-height: 228px;
  font-family: var(--vp-font-family-mono);
  font-size: 12.5px;
  line-height: 1.75;
  color: var(--vp-c-text-1);
  white-space: pre-wrap;
  word-break: break-all;
}
.prompt {
  color: var(--bc-accent);
}
.out {
  color: var(--vp-c-text-2);
}
.out.head {
  color: var(--vp-c-text-1);
  font-weight: 600;
}
@media (max-width: 960px) {
  .agents {
    grid-template-columns: 1fr;
  }
  .items a {
    grid-template-columns: 1fr;
    gap: 2px;
  }
}
</style>
