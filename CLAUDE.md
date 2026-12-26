# moomooinvest — working notes for Claude sessions

## Trunk branch: `claude/investment-rules-stock-tiers-benvvw`

This is the repo's permanent trunk. It is also the actual GitHub default
branch, and it's what both automations read from:

- `.github/workflows/daily-price-check.yml` (GitHub Actions cron) only
  fires from the repo's default branch, by GitHub's own design.
- The "moomooinvest dashboard refresh" scheduled Routine (see
  `mcp__Claude_Code_Remote__list_triggers`) has this branch name hardcoded
  in its prompt — it clones, checks out, and pushes back to it directly.
- The Vercel project's "Production Branch" setting (see README's Hosting
  section) is also pinned to this branch name — that's what makes every
  push here auto-deploy the live dashboard. If this branch is ever renamed,
  update that Vercel setting too (Project Settings → Git), not just the
  Routine's prompt and this file.

The name looks like an ephemeral Claude-session branch (because it started
as one) but it is not disposable — treat it as this repo's `main`.

**If you're a Claude Code session working on this repo on a different
branch** (interactive sessions get their own auto-generated branch, e.g.
`claude/<slug>-<random>`): merge your work into `claude/investment-rules-stock-tiers-benvvw`
and push it there before you finish, not just to your own session branch.
Work left stranded on a throwaway session branch never reaches the daily
Routine or GitHub Actions — they only ever see this trunk branch. This bit
Claude once already (2026-08-23): a full round of feature work sat on
`claude/moomoo-skills-portfolio-w0orcr` for two commits before anyone
noticed the scheduled dashboard refresh was silently rebuilding from the
old code on trunk instead.

If you ever get real permission/ability to change the repository's actual
GitHub default-branch setting (not available via the standard GitHub MCP
tools as of this writing — there's no repo-settings-update tool, only
branch/PR/file/issue operations) and want to rename trunk to something
less session-branch-looking (e.g. `main`), that's a reasonable cleanup —
just remember to also update the Routine's prompt (it hardcodes the branch
name) and this file.

## System overview

See `README.md` for the full DCA alert system design (tiers, MA ladder,
custom targets, valuation dashboard, etc.).

## Standing user preferences on ladder levels (recorded 2026-09-20)

Read `config/rung_notes.yaml` and the README section **"Your standing ladder
preferences"** before advising on, or changing, any rung level. The short
version of the rule the user stated:

- Default step between rungs is `drop_step_pct` = 5%. When a stock is in a
  **clear downtrend and already at a low price**, they'd rather step down
  **7%** instead — deeper entry, lower average cost — **but only where that
  7% level is still above the next real MA support**. If an MA sits above
  the 7% level, that MA stays the rung; the preference only widens steps
  that were synthetic to begin with.
- When several MAs are bunched (a few percent apart, so consecutive rungs
  read as near-repeats) and price has already fallen well below them, they'd
  rather **skip the shallow top rungs** and start the ladder at the deeper
  support (e.g. RKLB: "start with ma250 directly").
- ETFs are treated the other way: smaller expected drawdown, so the default
  5% step is fine (XLV).

**Implemented 2026-09-21** as a `ladder:` block per stock in
`config/stocks.yaml` (`drop_step_pct`, `start_ma`, `skip_top_rungs`), read
by `build_period_ladder` / `extend_with_drop_cascade` in
`scripts/engine.py`. 13 stocks carry one; the rest build exactly as before.
Two invariants to preserve when touching this:

- Rule 3 still decides every rung — whichever is **lower** of the next real
  MA support and the drop level. A widened step therefore never overrides
  an MA that sits deeper than it (this is why AMD's and LRCX's MA rungs
  didn't move), and that is the user's own rule, not a limitation.
- Ladders are frozen per refresh period, so `ladder_config` (the shape
  inputs) is stored in `state.json` and compared on every run — a config
  edit rebuilds that stock's ladder immediately instead of waiting out the
  period. A rebuild clears `fired_this_period`, so a fired record is
  carried over — re-stated at the rung's new level, keeping its original
  `first_hit_date` (tick ids embed that date, so this is what keeps the
  user's ✓ attached). Two conditions, both required: the rung id survived
  **and** its new level is at or above the level that actually fired. An id
  alone is not enough — re-anchoring a ladder can leave `rung-drop-1`
  pointing at a much deeper level that price never reached, and marking
  that fired would hide a rung the user hasn't bought.

### Rung note keys drift

Rung ids come from the MAs, so they move. `normalize_rung_id` in
`scripts/common.py` makes cluster-order flips (`ma-200+100` vs
`ma-100+200`) resolve to the same note, but a cluster merging or splitting
renames the rung for real. `build_dashboard.py` prints
`[rung_notes] note key matches no rung today: ...` to stderr in that case —
re-point the key in `config/rung_notes.yaml` when one shows up, rather than
letting the note silently render nowhere.

**Decided 2026-10-25: keep MA-composition keys. Do not switch to positional
keys (rung 1 / 2 / 3), and do not re-propose it.** Positional keys would
survive cluster splits, which is the drift that actually recurs — three
re-points in five weeks (IGV, MSFT, NBIS). But they fail the worse way round:
when a ladder is re-anchored by a `start_ma` / `start_level` / `skip_top_rungs`
change, position 1 becomes a genuinely different price, and the note would
silently follow it there and read as advice about a level the user never
wrote it for. A key that stops matching is loud and gets fixed; a key that
matches the wrong rung is silent and misleads. The user chose the loud
failure. Periodic manual re-points are the accepted cost.

## Downtrend guard (2026-10-30)

`trend_guard` in `config/rules.yaml`, `decide_trend_guard` in the engine.
In a downtrend (price < MA200 and < MA60, MA60 falling) a new period's
ladder is anchored 7% below the lower of the period-start price and the
deepest rung fired last period, instead of re-offering MA rungs that sit
above price. Invariants:

- Decided only when a period starts; stored as `trend_guard` in state and
  reused on any mid-period rebuild. Do not make it re-decide daily -- a
  mid-period re-anchor drops rungs that already fired (their ids vanish).
- It is deliberately NOT part of `ladder_config`, so adding it did not
  rebuild every ladder mid-period.
- `trend_today` is today's reading, display-only.

## Low-zone mode (2026-11-06)

`low_zone` in rules.yaml, `apply_low_zone` in the engine. State now carries
`base_ladder` (the frozen period ladder -- what the reuse/rebuild logic
reads) and `ladder` (its low-zone version, recomputed each run). Invariants:

- A fired rung is pinned at its fired level. Do not let unfired-rung
  recomputation move it, or every new low re-fires rung 1.
- The one-time drop of pre-mode fired rungs above rung 1's cap is the
  user's explicit choice (asked 2026-11-06) and is the only exception to the
  "never tidy fired entries" rule below. It runs only on the first low-zone
  evaluation of a period (`low_zone` absent from that period's prev state).

## Top panel = order sheet (2026-11-09)

The "reached but not ticked" summary is gone (user: skipping shallower rungs
by ticking was redundant). `render_order_sheet` / `order_plan` embed each
buying stock's rungs (ladder + drop cascade, same ids as the engine) and
`renderOrderSheet` in the browser picks: next unreached rung as the standing
order, a fill of the placed order, and the deepest reached-unbought rung as
"buy at market" -- never a shallower one. Invariants:

- Buys recorded from the panel must use the card's tick id
  (`ticker|rung-id|first_hit_date`, live date when not fired yet), so the
  card checkbox shows them ticked.
- Order marks are `order|TICKER` with `kind: "order"` in the KV tick map.
  Anything that lists ticks must skip them.
- Older `skipped: true` tick entries (from the 2026-11-07 grouped summary)
  can still exist; the card still labels them.
- A rung is consumed by a recorded buy/skip, never by `fired` alone. The
  floor is the lowest `level` of this ticker's non-order tick entries with
  `firstHit >= plan.start` (plus a filled order's placed level) -- matched
  by price and date, NOT by rung id: ids like `rung-drop-1` are reused by
  the next period's ladder at a different price (2026-11-19: a last-week
  order was shown as filled at this week's `rung-drop-1` level).
- A placed order (`order|TICKER`) is a fixed broker price. Fills are judged
  and recorded at `mark.level`; the panel only suggests moving it DOWN (by
  more than `order_amend_pct`), never up.
- Fill detection is `findFill`: placed price vs. `daily_lows` of every
  session since `placedAt` (New York dates) plus the live day low. Never
  infer a fill from `fired_this_period` or from today's low alone: both are
  gone after a period reset / the next day, and TSM and NVDA orders that
  had filled at the broker kept showing as open (2026-12-26). It also checks
  `extended_lows` (the user's orders fill pre/after-hours; 15-minute closes,
  since the bars' lows contain stray prints) and ignores a session that was
  already over when the order was placed. A fill only
  sets the floor for the period its date falls in. `api/notify.js` has a copy.

## Intraday lows (2026-11-12)

`market-open-price-check.yml` now runs hourly through the session and
records `intraday_low` / `intraday_low_date` (lowest 1-minute low of that New
York session), and copies it into `daily_lows` ({date: low}, last 70 sessions).
`run_check.py` carries `daily_lows` over, corrects it with Yahoo's official
daily lows (not stooq's, which are dividend-adjusted), and passes the close
date's low as `session_low`; the engine fires on `min(close, session_low)`.
`/api/quote` returns `dayLow` for the page. Both workflows share the
`state-writer` concurrency group because both push `data/state.json`.


## Push notifications (2026-11-12)

`api/push.js` (subscriptions, test), `api/notify.js` (decide + send),
`lib/push.js`, `lib/quote.js`. `notify.js` mirrors the panel's
`orderState` rules on `dashboard/plans.json` -- if you change how the panel
picks rungs (floor from buy/skip ticks, deepest-only), change `events()` in
`notify.js` too. An event is marked sent only after at least one device
received it. VAPID keys live in KV (`moomooinvest:push:vapid`); deleting
them invalidates every subscription.

## Where the user's buy history lives

Ticked-off rungs ("I actually bought this") are stored in the Vercel KV
database behind `api/ticks.js`, **not** in this repo. Cloning the repo does
not give you that history.

- If `data/ticks.json` exists, that is the archive `daily-price-check.yml`
  writes each run — read it.
- If it does not exist, the repository is still public and the archive step
  is deliberately skipping. Buy history in a public repo is published
  permanently, git history included, so do not commit it and do not print
  it into Actions logs (they inherit repository visibility). Both the daily
  job and the smoke test read the real visibility from the API each run and
  gate themselves on it — do not replace that check with an assumption.
- Only the user can change repository visibility; the GitHub MCP tools have
  no repo-settings operation.

`fired_this_period` is the period's MEMORY, not a list of rows to render. A
rung stays in it after price rises back above the level, and the dashboard
renders a checkbox only while `price <= level`. That combination is what
prevents a second buy into a level already taken this period: the tick id is
pinned to `first_hit_date`, so when price returns the same checkbox comes
back already ticked. Do not "tidy up" fired entries whose level is above the
current price -- that silently re-opens levels the user already bought.

Tick ids are `ticker|rung-id|first_hit_date`, and the dashboard's live-price
code mints that same id client-side for a rung the live price reaches during
the session (see `syncLiveCheckbox`). That is deliberate and load-bearing:
it is what lets an intraday tick survive into the evening run instead of
needing reconciliation. If you change how either side builds the id, change
both, or every intraday tick silently detaches.

Ticks are a personal record only. `run_check.py` never reads them, and a
ticked rung is still re-offered when its period resets — that is intended.
An action meant to change future alerting is a `custom_targets` entry.

## This sandbox cannot reach the live site

The network policy denies both `moomooinvest.vercel.app` and the upstream
quote provider, so you cannot curl the dashboard or `/api/quote` to check a
deploy. Run the **Live site smoke test** workflow instead (manual trigger)
and read its logs — a GitHub runner has plain internet access. Don't claim
a deploy is working without doing that.

## Sell targets and sell-only tiers (2026-09-23)

T5/T9 carry `buy_enabled: false` in `config/rules.yaml`: the user holds them
to sell out of, so `evaluate_stock` returns an empty ladder and no buy
triggers for them, and their cards show `sell_targets` only.

A sell target mirrors a buy rung -- it fires at or ABOVE its level -- and
never resets on a period boundary, like a custom target. When touching
either side, keep the two directions symmetric: `evaluate_sell_targets` in
the engine, and in the dashboard both the server-side `price >= level` check
and the browser's `rung.dataset.kind === "sell"` branch. A checkbox must
always carry `data-kind`, including the live-injected one, or the summary
files a sell as a buy.

`action` text ("sell half", "sell a covered call") is the user's wording.
Show it verbatim; do not infer position sizing from it.

## The dashboard is an installable PWA (2026-10-25)

`manifest.webmanifest`, `sw.js` and `icons/` all live at the repo ROOT, not
under `dashboard/`, because they must be served from the site root: a worker
at `/sw.js` is what gives it scope over `/`, and `start_url` is `/`.
`vercel.json` sets the manifest's content type and `no-cache` on the worker.

`sw.js` caches almost nothing on purpose. `/api/*` is never cached, and
navigation is network-first. Do not "optimise" this into a cache-first
worker: every freshness guarantee in this system would quietly stop holding,
and the page would look fine while showing old prices.

Icons are generated by `scripts/make_icons.py` (needs Pillow; the system PIL
in the sandbox is broken, install into a scratch dir with
`pip install --target <dir> Pillow` and set PYTHONPATH). Re-run it after
changing the mark; do not hand-edit the PNGs.
