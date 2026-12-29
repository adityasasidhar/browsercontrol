<script setup lang="ts">
import { withBase } from 'vitepress'
</script>

<template>
  <div class="grid">
    <!-- find -->
    <a class="tile span2" :href="withBase('/reference/navigation#find')">
      <div class="viz viz-find" aria-hidden="true">
        <div class="find-page">
          <div class="find-scroll">
            <span
              v-for="n in 10"
              :key="n"
              class="find-line"
              :class="{ hit: n === 7 }"
              :style="{ width: `${40 + ((n * 37) % 50)}%` }"
            >
              <template v-if="n === 7">Delete account</template>
            </span>
          </div>
          <span class="find-mark"><b>14</b></span>
        </div>
        <div class="find-query">
          <svg viewBox="0 0 24 24" width="14" height="14"><circle cx="11" cy="11" r="7" fill="none" stroke="currentColor" stroke-width="2" /><path d="M20 20l-3.5-3.5" stroke="currentColor" stroke-width="2" stroke-linecap="round" /></svg>
          find("Delete account")
        </div>
      </div>
      <div class="copy">
        <h3>Find anything on the page</h3>
        <p>Search text and labels across the whole page, off-screen content, iframes and shadow DOM included. It scrolls there and hands back the element's number.</p>
      </div>
    </a>

    <!-- act -->
    <a class="tile" :href="withBase('/reference/interaction#act')">
      <div class="viz viz-act" aria-hidden="true">
        <span class="step">type <b>3</b> "ada@…"</span>
        <span class="step">type <b>4</b> ••••••</span>
        <span class="step">click <b>5</b></span>
        <span class="shot">1 screenshot</span>
      </div>
      <div class="copy">
        <h3>Batch steps with act</h3>
        <p>Fill a whole form in one call and get one screenshot back.</p>
      </div>
    </a>

    <!-- chrome -->
    <a class="tile" :href="withBase('/recipes/your-chrome')">
      <div class="viz viz-cdp" aria-hidden="true">
        <span class="node">BrowserControl</span>
        <svg class="wire" viewBox="0 0 100 10" preserveAspectRatio="none"><line x1="0" y1="5" x2="100" y2="5" /></svg>
        <span class="node node-chrome"><i />Your Chrome</span>
        <span class="port">localhost:9222</span>
      </div>
      <div class="copy">
        <h3>Use your own Chrome</h3>
        <p>Attach over CDP and work in the sites you're already signed in to.</p>
      </div>
    </a>

    <!-- extract -->
    <a class="tile" :href="withBase('/recipes/extract-data')">
      <div class="viz viz-extract" aria-hidden="true">
        <div class="tbl">
          <span v-for="r in 4" :key="r" class="tr"><i /><i /><i /></span>
        </div>
        <span class="json">[{"name": "Halo", "price": 129}, …]</span>
      </div>
      <div class="copy">
        <h3>Extract data as JSON</h3>
        <p>Tables, links, or any fields you describe with selectors.</p>
      </div>
    </a>

    <!-- network -->
    <a class="tile" :href="withBase('/recipes/edge-states')">
      <div class="viz viz-net" aria-hidden="true">
        <span class="lane">
          <span class="pkt" style="left: 12%" />
          <span class="pkt" style="left: 46%" />
          <span class="pkt bad" style="left: 74%" />
        </span>
        <span class="net-label">GET /api/cart</span>
        <span class="net-status">500</span>
      </div>
      <div class="copy">
        <h3>Mock the network</h3>
        <p>Stub responses, force errors, block trackers, throttle to 3G or offline.</p>
      </div>
    </a>

    <!-- emulate -->
    <a class="tile" :href="withBase('/recipes/responsive')">
      <div class="viz viz-emu" aria-hidden="true">
        <div class="device desktop"><span /><span /><span /></div>
        <div class="device tablet"><span /><span /></div>
        <div class="device phone"><span /><span /></div>
      </div>
      <div class="copy">
        <h3>Emulate devices</h3>
        <p>Phones, tablets, dark mode, timezones, and locations.</p>
      </div>
    </a>

    <!-- devtools -->
    <a class="tile" :href="withBase('/recipes/debug')">
      <div class="viz viz-console" aria-hidden="true">
        <span class="log err">✕ TypeError: items is undefined</span>
        <span class="log warn">▲ 404 GET /api/users</span>
        <span class="log">› render took 412 ms</span>
        <span class="log">› POST /login → 200</span>
      </div>
      <div class="copy">
        <h3>Debug like DevTools</h3>
        <p>Console, page errors, request headers and bodies, HAR export.</p>
      </div>
    </a>

    <!-- export -->
    <a class="tile" :href="withBase('/recipes/record-tests')">
      <div class="viz viz-code" aria-hidden="true">
        <code><span class="cl"><span class="k">def</span> test_checkout(page):</span><span class="cl">  page.goto(<span class="s">"shop.test"</span>)</span><span class="cl">  page.get_by_label(<span class="s">"Email"</span>)…</span><span class="cl">  page.get_by_role(<span class="s">"button"</span>)…</span></code>
      </div>
      <div class="copy">
        <h3>Export a Playwright test</h3>
        <p>Turn what the agent did into a test you can keep and run in CI.</p>
      </div>
    </a>
  </div>
</template>

<style scoped>
.grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 14px;
  margin-top: 40px;
}
.tile {
  display: flex;
  flex-direction: column;
  border: 1px solid var(--bc-line);
  border-radius: 12px;
  background: var(--vp-c-bg);
  overflow: hidden;
  color: inherit;
  transition: border-color 0.15s;
}
.tile:hover {
  border-color: var(--bc-line-strong);
}
.span2 {
  grid-column: span 2;
}
.viz {
  position: relative;
  height: 172px;
  border-bottom: 1px solid var(--bc-line);
  background: var(--bc-surface);
  overflow: hidden;
  font-family: var(--vp-font-family-mono);
  font-size: 12px;
  color: var(--vp-c-text-2);
}
.copy {
  padding: 15px 17px 17px;
}
.copy h3 {
  margin: 0 0 4px;
  font-size: 1.02rem;
  font-weight: 620;
  letter-spacing: -0.015em;
  color: var(--vp-c-text-1);
}
.copy p {
  margin: 0;
  font-size: 13.5px;
  line-height: 1.55;
  color: var(--vp-c-text-2);
}

/* find */
.find-page {
  position: absolute;
  left: 7%;
  top: 14px;
  bottom: -1px;
  width: 52%;
  border: 1px solid var(--bc-line-strong);
  border-bottom: 0;
  border-radius: 8px 8px 0 0;
  background: var(--vp-c-bg);
  overflow: hidden;
}
.find-scroll {
  display: flex;
  flex-direction: column;
  gap: 9px;
  padding: 14px;
}
.find-line {
  display: block;
  height: 7px;
  border-radius: 3px;
  background: var(--bc-line);
  font-size: 0;
}
.find-line.hit {
  display: flex;
  align-items: center;
  height: 24px;
  width: auto !important;
  padding: 0 8px;
  border: 1.5px solid color-mix(in srgb, var(--bc-accent) 70%, transparent);
  border-radius: 5px;
  background: var(--bc-accent-soft);
  color: var(--vp-c-text-1);
  font-size: 11px;
  white-space: nowrap;
}
.find-mark {
  position: absolute;
  top: 75px;
  left: 45%;
  width: 38px;
  height: 24px;
  border: 1.5px dashed var(--bc-line-strong);
  border-radius: 5px;
}
.find-mark b {
  position: absolute;
  top: -9px;
  left: -8px;
  display: grid;
  place-items: center;
  width: 17px;
  height: 17px;
  font-size: 10px;
  color: var(--vp-c-bg);
  background: var(--bc-accent);
  border-radius: 4px;
}
.find-query {
  position: absolute;
  right: 7%;
  bottom: 18px;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 7px 11px;
  border: 1px solid var(--bc-line);
  border-radius: 7px;
  background: var(--vp-c-bg);
  color: var(--vp-c-text-1);
  font-size: 11.5px;
  white-space: nowrap;
}

/* act */
.viz-act {
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 8px;
  padding: 0 22px;
}
.step {
  color: var(--vp-c-text-2);
}
.step b {
  display: inline-grid;
  place-items: center;
  width: 16px;
  height: 16px;
  font-size: 10px;
  color: var(--vp-c-bg);
  background: var(--vp-c-text-1);
  border-radius: 3px;
}
.shot {
  align-self: flex-start;
  margin-top: 4px;
  padding: 2px 7px;
  border-radius: 4px;
  font-size: 10.5px;
  color: var(--bc-teal);
  background: color-mix(in srgb, var(--bc-teal) 12%, transparent);
}

/* chrome */
.viz-cdp {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 0 22px;
}
.node {
  padding: 6px 10px;
  border: 1px solid var(--bc-line-strong);
  border-radius: 6px;
  background: var(--vp-c-bg);
  color: var(--vp-c-text-1);
  font-size: 11px;
  white-space: nowrap;
}
.node-chrome {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.node-chrome i {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--bc-green);
}
.wire {
  width: 26px;
  height: 10px;
  flex: none;
}
.wire line {
  stroke: var(--bc-line-strong);
  stroke-width: 1.5;
  stroke-dasharray: 3 3;
}
.port {
  position: absolute;
  bottom: 24px;
  left: 50%;
  transform: translateX(-50%);
  font-size: 10.5px;
  color: var(--vp-c-text-3);
}

/* extract */
.viz-extract {
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 12px;
  padding: 0 22px;
}
.tbl {
  display: flex;
  flex-direction: column;
  gap: 5px;
}
.tr {
  display: grid;
  grid-template-columns: 2fr 1fr 1fr;
  gap: 6px;
}
.tr i {
  height: 9px;
  border-radius: 3px;
  background: var(--bc-line);
}
.tr:first-child i {
  background: var(--bc-line-strong);
}
.json {
  font-size: 11px;
  color: var(--bc-teal);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* network */
.viz-net {
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 14px;
  padding: 0 22px;
}
.lane {
  position: relative;
  height: 2px;
  background: var(--bc-line-strong);
  border-radius: 2px;
}
.pkt {
  position: absolute;
  top: -5px;
  width: 11px;
  height: 11px;
  border-radius: 3px;
  background: var(--bc-green);
}
.pkt.bad {
  background: var(--bc-red);
}
.net-label {
  color: var(--vp-c-text-1);
  font-size: 11.5px;
}
.net-status {
  align-self: flex-start;
  padding: 1px 7px;
  border-radius: 4px;
  font-size: 10.5px;
  font-weight: 600;
  color: var(--bc-red);
  background: color-mix(in srgb, var(--bc-red) 12%, transparent);
}

/* emulate */
.viz-emu {
  display: flex;
  align-items: flex-end;
  justify-content: center;
  gap: 14px;
  padding-bottom: 34px;
}
.device {
  display: flex;
  flex-direction: column;
  gap: 5px;
  padding: 8px;
  border: 1.5px solid var(--bc-line-strong);
  border-radius: 6px;
  background: var(--vp-c-bg);
}
.device span {
  display: block;
  height: 6px;
  border-radius: 2px;
  background: var(--bc-line);
}
.device.desktop {
  width: 90px;
}
.device.tablet {
  width: 56px;
}
.device.phone {
  width: 30px;
}
.device.phone span {
  height: 4px;
}

/* console */
.viz-console {
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 7px;
  padding: 0 18px;
  font-size: 11.5px;
}
.log {
  color: var(--vp-c-text-2);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.log.err {
  color: var(--bc-red);
}
.log.warn {
  color: var(--bc-yellow);
}

/* code */
.viz-code {
  display: flex;
  flex-direction: column;
  justify-content: center;
  padding: 0 18px;
}
.cl {
  display: block;
  color: var(--vp-c-text-2);
  font-size: 11.5px;
  line-height: 1.9;
  white-space: nowrap;
}
.k {
  color: var(--bc-mauve);
  font-weight: 600;
}
.s {
  color: var(--bc-green);
}

@media (max-width: 960px) {
  .grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (max-width: 640px) {
  .grid {
    grid-template-columns: 1fr;
  }
  .span2 {
    grid-column: auto;
  }
}
</style>
