<script setup lang="ts">
import { withBase } from 'vitepress'
import FeatureGrid from './FeatureGrid.vue'
import AgentSection from './AgentSection.vue'
import Benchmarks from '../Benchmarks.vue'
import InstallBox from '../InstallBox.vue'
import { data } from '../../tools.data'

const clients = [
  'Claude Code',
  'Claude Desktop',
  'Cursor',
  'VS Code Copilot',
  'Gemini CLI',
  'Cline',
  'Zed',
  'Continue',
  'OpenCode',
  'Python MCP SDK',
  'Any MCP client',
]
</script>

<template>
  <div class="home">
    <!-- Hero -->
    <section class="hero">
      <div class="hero-copy">
        <h1 class="hero-title">
          Your agent
          <span class="hero-mark">sees</span>
          the page.
        </h1>
        <p class="hero-lede">
          BrowserControl is a local MCP server that gives AI agents a real Chromium or Firefox browser.
          Every action returns a screenshot with a number on everything clickable, so your
          agent says <code>click(7)</code> instead of guessing selectors.
        </p>
        <div class="hero-install">
          <InstallBox />
        </div>
        <div class="hero-actions">
          <a class="btn btn-primary" :href="withBase('/guide/quickstart')">Get started <span aria-hidden="true">→</span></a>
          <a class="btn" :href="withBase('/reference/')">Browse {{ data.count }} tools</a>
        </div>
      </div>
      <div class="hero-demo">
        <img
          class="hero-demo-img"
          :src="withBase('/images/demo.webp')"
          width="731"
          height="488"
          alt="Real recording on nationalrail.co.uk: the agent rejects the cookie banner, opens the journey planner, types Kings Cross and Edinburgh into numbered fields and picks each station from the suggestions, unticks a Booking.com box, and gets times and prices"
        />
      </div>
    </section>

    <!-- Benchmark -->
    <section id="benchmark" class="section">
      <p class="eyebrow">Benchmark</p>
      <h2 class="section-title">Fewer steps, <em>fewer tokens.</em></h2>
      <p class="section-lede">
        The same agent and model on the same web tasks, with only the browser server changed.
      </p>
      <Benchmarks />
    </section>

    <!-- The loop -->
    <section class="section">
      <p class="eyebrow">How it works</p>
      <h2 class="section-title">One loop. <em>Act, settle, look.</em></h2>
      <p class="section-lede">
        Every tool runs the same cycle, so the agent always acts on a picture of the page as it is
        right now.
      </p>
      <ol class="loop">
        <li>
          <div class="loop-viz viz-act"><code>click(<b>7</b>)</code></div>
          <h3><span class="loop-n">1</span> Act</h3>
          <p>The agent names an element by its number. BrowserControl finds that exact element again, in its frame, through shadow DOM, and refuses if it moved.</p>
        </li>
        <li>
          <div class="loop-viz viz-settle">
            <span class="settle-row"><i style="--w: 100%" /> load</span>
            <span class="settle-row"><i style="--w: 78%" /> network quiet</span>
            <span class="settle-row"><i style="--w: 62%" /> DOM quiet</span>
          </div>
          <h3><span class="loop-n">2</span> Settle</h3>
          <p>No fixed sleeps. It waits for the page load, in-flight requests, and DOM changes to finish, within a time budget.</p>
        </li>
        <li>
          <div class="loop-viz viz-look">
            <span class="look-box" style="left: 10%; top: 18%; width: 34%; height: 22%"><b>1</b></span>
            <span class="look-box" style="left: 52%; top: 18%; width: 38%; height: 22%"><b>2</b></span>
            <span class="look-box" style="left: 10%; top: 54%; width: 80%; height: 26%"><b>3</b></span>
          </div>
          <h3><span class="loop-n">3</span> Look</h3>
          <p>A fresh screenshot comes back with numbered boxes and a matching text list. Elements still on the page keep their numbers; new ones get new numbers.</p>
        </li>
      </ol>
    </section>

    <!-- Statement -->
    <section class="statement">
      <p class="statement-text">
        Selectors break when a site changes.
        <span class="statement-mark"><b>7</b>Numbers</span>
        come from what is on screen right now.
      </p>
      <div class="facts">
        <div><strong>Stale IDs are refused.</strong> If an element moved or vanished since the screenshot, the tool says so and hands back a fresh one instead of clicking the wrong thing.</div>
        <div><strong>Every frame counts.</strong> Controls inside iframes, cross-origin ones included, and open shadow roots get numbers too.</div>
        <div><strong>Covered means unnumbered.</strong> A control hidden under a cookie banner or modal gets no number, which tells the agent to deal with the overlay first.</div>
      </div>
    </section>

    <!-- Features -->
    <section class="section">
      <p class="eyebrow">What it can do</p>
      <h2 class="section-title">A whole browser, <em>not just clicks.</em></h2>
      <p class="section-lede">
        Read, extract, debug, mock, emulate, and record, all from the same MCP server and the same
        numbered screenshots.
      </p>
      <FeatureGrid />
    </section>

    <!-- Agents -->
    <AgentSection />

    <!-- Clients -->
    <section class="clients" aria-label="Works with">
      <p class="eyebrow">Works with</p>
      <ul class="client-list">
        <li v-for="c in clients" :key="c">{{ c }}</li>
      </ul>
    </section>

    <!-- CTA -->
    <section class="cta">
      <h2 class="cta-title">Your agent is <em>one command</em> away from a browser.</h2>
      <div class="cta-install"><InstallBox /></div>
      <div class="hero-actions center">
        <a class="btn btn-primary" :href="withBase('/guide/quickstart')">Read the quickstart <span aria-hidden="true">→</span></a>
        <a class="btn" href="https://github.com/adityasasidhar/browsercontrol">Star on GitHub</a>
      </div>
    </section>
  </div>
</template>

<style scoped>
.home {
  --pad: clamp(20px, 4vw, 48px);
  max-width: 1360px;
  margin: 0 auto;
  padding: 0 var(--pad);
  overflow-x: clip;
}

/* Hero */
.hero {
  display: grid;
  grid-template-columns: minmax(0, 0.86fr) minmax(0, 1.14fr);
  gap: clamp(32px, 4vw, 56px);
  align-items: center;
  padding: clamp(40px, 7vw, 88px) 0 24px;
}
.hero-copy {
  min-width: 0;
}
.hero-demo {
  align-self: center;
  position: relative;
  top: -20px;
  min-width: 0;
}
.hero-demo-img {
  display: block;
  width: 100%;
  height: auto;
}
.hero > *,
.hero-install,
.cta-install {
  min-width: 0;
}
.hero-title {
  margin: 0 0 18px;
  font-size: clamp(2.65rem, 1.7rem + 3.8vw, 4.5rem);
  line-height: 1.04;
  letter-spacing: -0.04em;
  font-weight: 640;
  color: var(--bc-ink);
}
.hero-mark {
  color: var(--bc-accent);
}
.hero-lede {
  max-width: 540px;
  margin: 0;
  font-size: clamp(1.05rem, 1rem + 0.25vw, 1.18rem);
  line-height: 1.65;
  color: var(--vp-c-text-2);
}
.hero-lede code,
.section-lede code {
  font-family: var(--vp-font-family-mono);
  font-size: 0.9em;
  color: var(--vp-c-text-1);
  background: var(--vp-code-bg);
  padding: 0.1em 0.35em;
  border-radius: 5px;
}
.hero-install {
  margin: 28px 0 20px;
}
.hero-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}
.hero-actions.center {
  justify-content: center;
}
.btn {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  height: 40px;
  padding: 0 16px;
  border-radius: 8px;
  font-size: 14.5px;
  font-weight: 550;
  border: 1px solid var(--bc-line-strong);
  color: var(--vp-c-text-1);
  transition:
    border-color 0.15s,
    background-color 0.15s;
}
.btn:hover {
  border-color: color-mix(in srgb, var(--bc-accent) 60%, var(--vp-c-text-1));
  background: var(--bc-surface);
}
.btn-primary {
  background: var(--vp-c-text-1);
  border-color: var(--vp-c-text-1);
  color: var(--vp-c-bg);
}
.btn-primary:hover {
  background: color-mix(in srgb, var(--vp-c-text-1) 86%, var(--vp-c-bg));
  border-color: color-mix(in srgb, var(--vp-c-text-1) 86%, var(--vp-c-bg));
}

/* Sections */
.section {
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
.section-title,
.cta-title {
  font-size: clamp(1.85rem, 1.35rem + 2.2vw, 2.9rem);
  line-height: 1.1;
  letter-spacing: -0.032em;
  font-weight: 630;
  color: var(--bc-ink);
  margin: 0;
  max-width: 760px;
}
.section-title em,
.cta-title em {
  font-style: normal;
  color: var(--bc-accent);
}
.section-lede {
  max-width: 600px;
  margin: 16px 0 0;
  font-size: 1.05rem;
  line-height: 1.65;
  color: var(--vp-c-text-2);
}

/* Loop */
.loop {
  list-style: none;
  padding: 0;
  margin: 40px 0 0;
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 16px;
  counter-reset: none;
}
.loop li {
  padding: 18px;
  border: 1px solid var(--bc-line);
  border-radius: 12px;
  background: var(--vp-c-bg);
}
.loop h3 {
  display: flex;
  align-items: center;
  gap: 10px;
  margin: 18px 0 6px;
  font-size: 1.1rem;
  font-weight: 620;
  letter-spacing: -0.015em;
  color: var(--vp-c-text-1);
}
.loop-n {
  display: grid;
  place-items: center;
  width: 23px;
  height: 23px;
  font-family: var(--vp-font-family-mono);
  font-size: 12px;
  font-weight: 700;
  color: var(--bc-accent);
  border: 1.5px solid color-mix(in srgb, var(--bc-accent) 50%, transparent);
  border-radius: 6px;
}
.loop p {
  margin: 0;
  font-size: 14px;
  line-height: 1.6;
  color: var(--vp-c-text-2);
}
.loop-viz {
  position: relative;
  height: 146px;
  border-radius: 8px;
  border: 1px solid var(--bc-line);
  background: var(--bc-surface);
  overflow: hidden;
}
.viz-act {
  display: grid;
  place-items: center;
}
.viz-act code {
  position: relative;
  z-index: 1;
  font-family: var(--vp-font-family-mono);
  font-size: 21px;
  padding: 8px 16px;
  border-radius: 8px;
  background: var(--vp-c-bg);
  border: 1px solid var(--bc-line);
  color: var(--vp-c-text-1);
}
.viz-act b {
  color: var(--bc-accent);
}
.viz-settle {
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 12px;
  padding: 0 22px;
  font-family: var(--vp-font-family-mono);
  font-size: 12.5px;
  color: var(--vp-c-text-2);
}
.settle-row {
  display: flex;
  align-items: center;
  gap: 10px;
}
.settle-row i {
  position: relative;
  flex: 0 0 120px;
  height: 6px;
  border-radius: 99px;
  background: var(--bc-line);
  overflow: hidden;
}
.settle-row i::after {
  content: '';
  position: absolute;
  inset: 0;
  width: var(--w, 100%);
  background: var(--bc-green);
  opacity: 0.75;
  border-radius: 99px;
}
.look-box {
  position: absolute;
  border: 1.5px solid color-mix(in srgb, var(--bc-accent) 70%, transparent);
  border-radius: 5px;
  background: var(--bc-accent-soft);
}
.look-box b {
  position: absolute;
  top: -9px;
  left: -8px;
  display: grid;
  place-items: center;
  width: 17px;
  height: 17px;
  font-family: var(--vp-font-family-mono);
  font-size: 10.5px;
  color: var(--vp-c-bg);
  background: var(--bc-accent);
  border-radius: 4px;
}

/* Statement */
.statement {
  margin-top: clamp(72px, 9vw, 120px);
  padding: clamp(36px, 5vw, 64px) 0;
  border-top: 1px solid var(--bc-line);
  border-bottom: 1px solid var(--bc-line);
}
.statement-text {
  max-width: 940px;
  margin: 0;
  font-size: clamp(1.6rem, 1rem + 2.3vw, 2.7rem);
  line-height: 1.22;
  letter-spacing: -0.03em;
  font-weight: 560;
  color: var(--vp-c-text-3);
}
.statement-mark {
  position: relative;
  display: inline-block;
  padding: 0 0.15em;
  margin: 0 0.1em;
  color: var(--vp-c-text-1);
  border: 2px solid var(--bc-accent);
  border-radius: 6px;
  background: var(--bc-accent-soft);
}
.statement-mark b {
  position: absolute;
  top: -0.75em;
  left: -0.85em;
  display: grid;
  place-items: center;
  width: 1.45em;
  height: 1.45em;
  line-height: 1;
  font-family: var(--vp-font-family-mono);
  font-size: 0.4em;
  color: var(--vp-c-bg);
  background: var(--bc-accent);
  border-radius: 4px;
}
.facts {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 32px;
  margin-top: 44px;
}
.facts div {
  font-size: 14.5px;
  line-height: 1.65;
  color: var(--vp-c-text-2);
  padding-left: 16px;
  border-left: 1px solid var(--bc-line-strong);
}
.facts div:nth-child(2) {
  border-left-color: color-mix(in srgb, var(--bc-accent) 45%, transparent);
}
.facts div:nth-child(3) {
  border-left-color: color-mix(in srgb, var(--bc-green) 40%, transparent);
}
.facts strong {
  display: block;
  color: var(--vp-c-text-1);
  font-weight: 620;
  margin-bottom: 4px;
}

/* Clients */
.clients {
  padding: clamp(64px, 9vw, 104px) 0 0;
}
.client-list {
  list-style: none;
  padding: 0;
  margin: 18px 0 0;
  display: flex;
  flex-wrap: wrap;
  gap: 10px 12px;
}
.client-list li {
  font-size: 14px;
  font-weight: 500;
  color: var(--vp-c-text-2);
  padding: 6px 12px;
  border: 1px solid var(--bc-line);
  border-radius: 999px;
  background: var(--vp-c-bg);
  transition:
    border-color 0.15s,
    color 0.15s;
}
.client-list li:hover {
  border-color: color-mix(in srgb, var(--bc-accent) 45%, transparent);
  color: var(--vp-c-text-1);
}

/* CTA */
.cta {
  margin: clamp(72px, 9vw, 120px) 0 88px;
  padding: clamp(36px, 5vw, 64px) var(--pad);
  border: 1px solid var(--bc-line);
  border-radius: 16px;
  text-align: center;
  background: var(--bc-surface);
}
.cta-title {
  margin: 0 auto;
}
.cta-install {
  display: flex;
  justify-content: center;
  margin: 28px 0 20px;
  text-align: left;
}
.cta-install :deep(.install) {
  width: 100%;
}

@media (max-width: 960px) {
  .hero {
    grid-template-columns: 1fr;
  }
  .loop,
  .facts {
    grid-template-columns: 1fr;
  }
}
@media (max-width: 640px) {
  .hero-title {
    font-size: 2.5rem;
  }
}
</style>
