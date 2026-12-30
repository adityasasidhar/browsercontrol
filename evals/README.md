# Browser MCP benchmark

Compares BrowserControl, [Playwright MCP](https://github.com/microsoft/playwright-mcp) and
[Chrome DevTools MCP](https://github.com/ChromeDevTools/chrome-devtools-mcp) with the same agent
(OpenCode), model, tasks, Chrome and viewport. It measures success, tokens, cost, time, steps and
tool errors.

```bash
uv run evals/run.py --selfcheck                                # free: a scripted model, ~30 s
uv run evals/run.py --model minimax-coding-plan/DeepSeek-Flash       # smoke: 3 tasks x 3 servers
uv run evals/run.py --suite core --seeds 0,1,2                 # 34 tasks x 3 servers x 3 seeds
uv run evals/run.py --suite tools                              # 5 tasks that need a special tool
uv run evals/real.py --tasks gomail-4,udriver-3               # REAL v2; all 111 tasks by default
python3 evals/report.py evals/results/<run>                    # rebuild the report
```

It needs `opencode` (logged in to a provider), Chrome, `npm` and `uv sync`. Results go to
`evals/results/<model>-<suite>/`: `episodes.jsonl`, `report.md` and one trace per episode. The same
command resumes a stopped run and retries episodes lost to provider errors. Real runs spend
provider credit.

## What is held equal

- Tasks come from [MiniWoB++](https://miniwob.farama.org/). The page scores itself, so there is no
  LLM judge, and a seed gives every server the same instance. The harness removes the 10-30 s limit
  (shorter than a few LLM steps), hides the score, and accepts only the first answer.
- Each episode has a new OpenCode process, MCP server and browser profile.
- OpenCode waits at most 2 s for an MCP server before it asks the model, without the server's tools
  if need be. An attempt that never used a browser tool is therefore recorded as `infra` and
  repeated, up to three times, instead of scored. Run on a quiet computer, or lower `--jobs`, if
  many are repeated.
- The agent may use only the server's tools and `read` in its empty working directory, because
  Playwright MCP writes its snapshots to files there. Scripts that touch the score count as failures.
- Servers keep their defaults. BrowserControl also has optional variants for `--arms`:
  `browsercontrol-text` (no screenshots), `browsercontrol-core` (`BROWSER_TOOLSETS=core`), and
  `browsercontrol-on-demand` (`BROWSER_TOOL_LOADING=on-demand`). `BCE_SOURCE=<checkout>` runs
  BrowserControl from another checkout, such as a worktree.
- Every server's tools are listed to the model in full. OpenCode's default "code mode" loads MCP
  tools on demand instead, so its users may see a smaller token gap than this benchmark does.
- Servers are compared only on episodes that all of them finished.

## Reading the numbers

- Input tokens include cached ones. Cost uses DeepSeek's list price (`PRICE` in `report.py`), as
  free and subscription routes report zero. Change it for another model.
- Task time starts at the first model step. OpenCode's start-up is in `startup_s`.
- Three smoke tasks only prove that the setup works. Use `core` with three seeds before quoting a
  difference, and quote its interval.
- MiniWoB++ pages are tiny. They test control and widgets, and they understate the cost of large
  snapshots on real sites, so do not generalise token results to the whole web.

## Other benchmarks

| Benchmark | Tasks | Scoring | Use it for |
|---|---|---|---|
| **MiniWoB++** (built in) | 34 selected | In the page | Cheap, repeatable; widgets and pointer work |
| [WebArena-Verified](https://github.com/ServiceNow/webarena-verified) | 812, or 258 "hard" | Deterministic, from the answer and network trace | The next one to add: realistic self-hosted sites with large pages |
| [REAL](https://arxiv.org/abs/2504.11543) | 112 on 11 site replicas | State checks; LLM judge for retrieval tasks | Realistic consumer sites without hosting WebArena |
| [Online-Mind2Web](https://github.com/OSU-NLP-Group/Online-Mind2Web) | 300 on 136 live sites | LLM judge | Outside validity; sites change and block bots |

WebVoyager is not recommended: it covers 15 live sites, and its high scores
[are probably inflated](https://arxiv.org/abs/2504.01382).
