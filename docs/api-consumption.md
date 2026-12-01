# Buildbot API consumption — browser client

This document quantifies how much data the WebKit Bots Dashboard fetches from the
WebKit Buildbot APIs (`build.webkit.org` and `ews-build.webkit.org`) **from the
visitor's browser**, per page refresh. It is intended for the WebKit sysadmins as a
transparency check on our API usage.

**Scope:** browser (client-side) requests only. The dashboard also has an optional
server-side "digest" cron that pre-aggregates data, but it is **currently disabled**
and is therefore excluded here; it will be measured separately.

Endpoint sizes were measured on **2026-07-08** and re-checked on **2026-07-10**
(the `builders` payload moved 5,351 → 5,421 B gzip; raw unchanged — no material
drift). The EWS builds requests of `gardening.html` changed shape and were
re-measured on **2026-11-26**; builder counts were re-checked the same day. The
steps request (now with step timings) and the builder page's step overview were
measured on **2026-12-01**.
Because a request without an `Origin` header is answered normally, real payload
sizes are directly measurable with `curl`.

---

## TL;DR

- A refresh is a **full page reload every 5 minutes**.
- Auto-refresh **pauses whenever the browser tab is hidden** — a backgrounded tab
  makes **zero** requests.
- Low-priority builder groups are **collapsed by default and only fetched when
  expanded**, which keeps the default page load small.
- All API responses are **gzip-compressed**; the figures below are over-the-wire.
- The two dashboards cost roughly **25–28 requests / 12–14 KB per refresh**, i.e.
  about **0.14–0.17 MB per hour per open tab**, and only while the tab is visible.

---

## How the dashboard fetches

**Refresh model** (`lib/auto-refresh.js`)

- `REFRESH_INTERVAL_MS = 300_000` (5 minutes). The timer fires `location.reload()`, so
  each refresh re-runs the page's full init path — there is no partial polling.
- Refresh is scheduled only while the tab is visible; a `visibilitychange` handler
  cancels the timer when hidden and reschedules on return. Backgrounded tabs generate
  no traffic.

**Lazy low-priority groups** (`components/lazy-details.js`)

Each dashboard renders only the builders being actively watched. Low-priority groups
("Other", "JSCOnly", "Retired") sit in collapsed `<details>` sections whose builder
tables — and therefore their API calls — are built **only on first expand**. On
`gardening.html` that defers 61 of 75 post-commit builders; on `index.html`, 53.

**Per-builder caching** (`lib/api.js`, `getLastBuilds`)

Each builder row issues a 2-build probe to check current state; results are cached in
`localStorage` and the cache **survives the reload**. Steady state is therefore **1
request per builder per refresh**; a builder that produced a new build since the last
reload costs a second, larger fetch. EWS builder tables have no cache and always issue
**two requests per queue**: its in-progress builds (`complete__eq=false`, up to 50,
4 fields) and its last 15 finished builds (`complete__eq=true`, 6 fields). They are
separate because EWS queues run many builds in parallel, so "current" and "last
finished" can't be told apart by position in a single list; the 15-build window also
lets the page count builds EWS skipped (closed PR, outdated hash) as a churn signal.

**Step verdicts** (`lib/steps.js`)

Build-bot sections distinguish a broken build from test failures by inspecting a
build's steps. This is **conditional**: a green build implies every step passed, so no
steps request is made. A red build costs one extra request, and the result is cached
per `buildid` (steps of a completed build are immutable), so it is paid **once per new
build**, not once per refresh. The cache keeps the 200 most recent builds per browser.

**Step overview** (`builder.html`, `components/step-overview-table.js`)

The builder page of a test or perf bot (Buildbot tags `Tests`, `BuildAndTest` or `Perf`;
post-commit only) shows the latest 5 builds with each test step's result. It needs each
build's steps: **5 requests on a first visit**. Finished builds' steps go into the same
per-`buildid` cache, so later refreshes only fetch **running** builds (their steps keep
changing): typically 1 request per refresh, 0 when nothing is running. The 5 builds
themselves come from the job list the page already loads, except when the job list is on
page 2 or later, which costs one small extra `builds?order=-number&limit=5` request.
Build-only bots (`Build` tag) and EWS builders make no extra requests.

---

## Measurement methodology

Each endpoint was fetched twice — once with `--compressed` (matching browser
behaviour) for the over-the-wire size, once without for the raw JSON size:

```sh
curl -s --compressed -o /dev/null -w '%{size_download}' -H 'Accept-Encoding: gzip' "<url>"
curl -s            -o /dev/null -w '%{size_download}'                              "<url>"
```

All responses returned `Content-Encoding: gzip`. (The 2026-11-26 EWS measurement made
one `--compressed` request per URL, taking the gzip size from the transfer and the raw
size from the decompressed body.)

---

## Per-endpoint unit costs

| Endpoint | Host | gzip | raw |
|----------|------|-----:|----:|
| `builders?field=builderid&name&tags&masterids` | build | 5,421 B | 79,910 B |
| `buildrequests?complete__eq=false` | build | 3,061 B | 75,417 B |
| `workers` | build | 8,035 B | 187,249 B |
| `builders/{id}/builds?order=-number&limit=2` (probe) | build | **257 B / builder** | 806 B |
| `builders/{id}/builds?order=-number&limit=7` (cache miss) | build | **365 B / builder** | 2,691 B |
| `builds/{buildid}/steps?field=…` (incl. timings) | build | **854 B / build** (38 steps) | 7,503 B |
| `builders/{id}/builds?limit=100&...&property=identifier` | build | 2,656 B | 46,454 B |
| `builders/{id}` (single) | build | 160 B | 160 B |
| `builders?field=...` | ews | 1,915 B | 23,054 B |
| `buildrequests?complete__eq=false` | ews | 6,439 B | 195,861 B |
| `workers` | ews | 5,962 B | 219,572 B |
| `builders/{id}/builds?complete__eq=false&limit=50&field=…` (running) | ews | **129–161 B / queue** (avg ~148) | 205–1,100 B |
| `builders/{id}/builds?complete__eq=true&limit=15&field=…` (last finished) | ews | **250–657 B / queue** (avg ~421) | 2,948–3,938 B |

---

## Per-page consumption per 5-min refresh (gzip, over-the-wire)

"Warm" = steady state (probe only per builder). "Active" = upper bound where every
rendered builder produced a new build in the interval (a cold first load behaves like
Active). Real traffic sits between, close to Warm.

| Page | Host(s) | Builders fetched | Requests (warm → active) | Bytes (warm → active) |
|------|---------|-----------------:|-------------------------:|----------------------:|
| `index.html` (Bot Watcher, landing) | build | 22 + 2 time-limit | 25 → 49 | ~11.6 KB → ~20.3 KB |
| `gardening.html` | build + ews | 14 + 6 EWS | 28 → 42 | ~14.3 KB → ~19.4 KB |
| `queue.html` | build | — | 3 | ~16.5 KB |
| `ews-queue.html` | ews | — | 3 | ~14.3 KB |
| `builder.html` (detail) | build *or* ews | — | ~4 (+1 per running build on test bots) | ~14 KB (+~0.85 KB) |
| `worker.html` (detail) | build *or* ews | — | ~3 | ~2 KB |

Worked example — `gardening.html`, warm:
`builders`(5.4) + EWS `builders`(1.9) + 14 × probe(3.6) + 6 × EWS running(0.9) + 6 × EWS
finished(2.5) ≈ **14.3 KB / 28 requests**. The EWS part (12 requests, ~3.4 KB) doesn't
shrink when warm, since it has no cache.

**Step verdicts on top of the above.** Only red builds in the step-aware sections cost
a request, and only once per new build thanks to the per-`buildid` cache. In practice
about 5–6 builders are persistently red (the two merged debug bots, the JS-Tests bots,
and the stable-branch bot), so a cold load adds ~5–6 requests / ~4.5 KB, and subsequent
refreshes add ~0 until those builders produce new builds.

**On-demand cost of expanding a collapsed group** (user action, not per refresh):

| Group | Page | Builders fetched on expand |
|---|---|---:|
| Other post-commit bots | `gardening.html` | 23 |
| Retired builders | `gardening.html` | 38 |
| Other / JSCOnly / Retired | `index.html` | 15 / 0 / 38 |

---

## Aggregate per open tab

At 12 refreshes/hour, and **only while the tab is visible**:

| Page | Warm | Active (upper bound) |
|---|---|---|
| `index.html` | ~0.14 MB/hr, ~300 req/hr | ~0.24 MB/hr, ~590 req/hr |
| `gardening.html` | ~0.17 MB/hr, ~340 req/hr | ~0.23 MB/hr, ~500 req/hr |

---

## Notes and caveats

- **The byte figures are the production path.** In production the browser calls
  `build.webkit.org` directly and negotiates compression automatically:
  `Accept-Encoding` is a *forbidden header name* in the Fetch spec, so the page cannot
  opt in or out — the browser always requests gzip and transparently decompresses. The
  gzip column is therefore what users actually transfer. Note that the local development
  proxies (`dev-proxy.py`, `buildbot-proxy.py`) relay responses **uncompressed**, so a
  measurement taken through a dev proxy shows roughly 15× more bytes (79,910 B instead of
  5,421 B for `builders`) and will not match this document.
- **Linear in builder count.** Consumption scales with the number of *rendered* builders.
  The unit costs above allow recomputation for the exact counts seen in server logs.
- **Pages that do not auto-refresh** hit the API only on load or explicit user action:
  `job-duration.html` (one `builds?limit=N&offset=…` per builder selected, job-count
  change or page; ~2.7 KB at the default 100 builds),
  `results-stats.html` (0 direct requests to `*.webkit.org` — it uses a local file and a
  separate proxy in front of `results.webkit.org`), `pass-ratio.html` and
  `daily-trend.html` (same-origin static `./digest/**` JSON only), and `legacy/*`.
- **Step overview, first visit.** `builder.html` on a test or perf bot costs 5 extra
  steps requests (~4 KB) the first time a browser opens it; see "Step overview" above.
- **`bot-watcher.html` is a redirect** to `index.html`, which now serves the Bot Watcher
  dashboard; the former "tiered view" has been removed. Redirect cost is negligible.
- **Server-side digest cron excluded** — currently disabled; to be measured separately.
- **First load vs refresh.** A cold load (empty `localStorage`) fetches full build lists
  and step verdicts, matching the Active column; later refreshes fall back to Warm plus
  a few misses.
