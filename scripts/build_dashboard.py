#!/usr/bin/env python3
"""Render dashboard/index.html from data/state.json + config.

Pure templating, no network needed. Run after run_check.py (and, on Mondays,
after the Morningstar fair-value refresh) to produce the file that then gets
published as the Artifact dashboard.
"""
import datetime as dt
import json
import sys
from zoneinfo import ZoneInfo

from common import DATA_DIR, ROOT, load_rules, load_rung_notes, load_state, load_stocks, normalize_rung_id
from engine import extend_with_drop_cascade

TIER_ORDER = ["T1", "T2", "T3", "T3.5", "T5", "T9"]
NY = ZoneInfo("America/New_York")


def format_et_label(iso_ts: str | None) -> str:
    if not iso_ts:
        return ""
    try:
        ts = dt.datetime.fromisoformat(iso_ts)
    except ValueError:
        return ""
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=dt.timezone.utc)
    return ts.astimezone(NY).strftime("%-I:%M %p ET")

TEMPLATE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<!-- Without this Android renders the page at a 980px desktop width and
     zooms out, which also stops it behaving as an installed app. -->
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>__TITLE__</title>
<link rel="manifest" href="/manifest.webmanifest">
<!-- Matches --bg in each scheme so the phone's status bar blends with the
     page instead of banding against it. -->
<meta name="theme-color" content="#f5f6f8" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#0d1117" media="(prefers-color-scheme: dark)">
<link rel="icon" href="/icons/icon-192.png" sizes="192x192" type="image/png">
<link rel="apple-touch-icon" href="/icons/apple-touch-icon.png">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="default">
<meta name="apple-mobile-web-app-title" content="moomooinvest">
<style>
:root{
  --bg:#f5f6f8; --surface:#ffffff; --surface-2:#eef0f3; --border:#dde1e7;
  --text:#12151c; --text-muted:#5b6472;
  --accent:#a8631f; --accent-soft:#f3e3d2;
  --good:#1f8a5f; --good-soft:#e3f3ec;
  --bad:#c23b3b; --bad-soft:#fbe9e8;
  --warn:#a8760f; --warn-soft:#f6ecd6;
  --font-display:"Iowan Old Style","Palatino Linotype",Georgia,"Times New Roman",serif;
  --font-body:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif;
}
@media (prefers-color-scheme: dark){
  :root:not([data-theme="light"]){
    --bg:#0d1117; --surface:#151a22; --surface-2:#1b2130; --border:#262d3a;
    --text:#e6e9ef; --text-muted:#939bab;
    --accent:#d99a4e; --accent-soft:#3a2c18;
    --good:#4cbf8a; --good-soft:#123526;
    --bad:#e0645f; --bad-soft:#3a1b1a;
    --warn:#d9a441; --warn-soft:#362a11;
  }
}
:root[data-theme="dark"]{
  --bg:#0d1117; --surface:#151a22; --surface-2:#1b2130; --border:#262d3a;
  --text:#e6e9ef; --text-muted:#939bab;
  --accent:#d99a4e; --accent-soft:#3a2c18;
  --good:#4cbf8a; --good-soft:#123526;
  --bad:#e0645f; --bad-soft:#3a1b1a;
  --warn:#d9a441; --warn-soft:#362a11;
}
*{box-sizing:border-box;}
body{
  background:var(--bg); color:var(--text); font-family:var(--font-body);
  margin:0; padding:2rem 1.25rem 4rem; line-height:1.45;
}
.wrap{max-width:1080px; margin:0 auto;}
h1{font-family:var(--font-display); font-weight:600; font-size:1.9rem; margin:0 0 .2rem; text-wrap:balance;}
.subtitle{color:var(--text-muted); font-size:.92rem; margin-bottom:1.5rem;}
.subtitle b{color:var(--text);}
.stale-banner{
  background:var(--warn-soft); border:1px solid var(--warn); color:var(--warn);
  border-radius:10px; padding:.7rem 1rem; font-size:.88rem; margin-bottom:1.25rem;
}
.order-sheet{
  background:var(--surface); border:1px solid var(--border); border-left:4px solid var(--accent);
  border-radius:12px; padding:.9rem 1.1rem; margin-bottom:1.25rem;
}
.order-sheet.clear{border-left-color:var(--good);}
.order-sheet h2{font-family:var(--font-display); font-size:1rem; margin:0 0 .15rem;}
.order-sheet .sum-sub{color:var(--text-muted); font-size:.78rem; margin-bottom:.6rem;}
.order-sheet ul{list-style:none; margin:0; padding:0; display:flex; flex-direction:column; gap:.35rem;}
.order-sheet ul + ul{margin-top:.35rem;}
.order-sheet li{padding:.4rem .55rem; border-radius:8px; background:var(--surface-2); cursor:pointer;}
.order-sheet li:hover{outline:1px solid var(--accent);}
.order-sheet li.needs{border-left:3px solid var(--accent);}
.order-sheet .o-head{display:flex; gap:.5rem; align-items:baseline; flex-wrap:wrap;}
.order-sheet .o-tick{font-family:var(--font-display); font-weight:700;}
.order-sheet .o-tier{
  color:var(--text-muted); font-size:.7rem; font-weight:700; border:1px solid var(--border);
  border-radius:999px; padding:.05rem .4rem;
}
.order-sheet .o-rule{color:var(--text-muted); font-size:.72rem; flex:1;}
.order-sheet .o-line{display:flex; gap:.5rem; align-items:center; flex-wrap:wrap; font-size:.82rem; margin-top:.25rem;}
.order-sheet .o-text{flex:1; font-variant-numeric:tabular-nums;}
.order-sheet .o-dist, .order-sheet .o-then{color:var(--text-muted); font-size:.74rem; white-space:nowrap;}
.order-sheet .o-status{font-size:.74rem; white-space:nowrap; color:var(--text-muted); margin-left:.3rem;}
.order-sheet .o-line.todo .o-status{color:var(--accent); font-weight:700;}
.order-sheet .o-line.amend .o-status{color:var(--warn); font-weight:700;}
.order-sheet .o-line.placed .o-status{color:var(--good);}
.order-sheet .o-line.now{color:var(--accent); font-weight:600;}
.order-sheet .o-line.filled{color:var(--good);}
.order-sheet .o-line.sell{color:var(--good); font-weight:600;}
.order-sheet button{
  font:inherit; font-size:.72rem; padding:.15rem .5rem; border-radius:6px;
  border:1px solid var(--border); background:var(--surface); color:var(--text); cursor:pointer;
}
.rung.sell{border-color:var(--good); background:var(--good-soft);}
.rung.sell.pending{background:transparent; border-style:dashed;}
.rung.sell .amt{color:var(--good);}
.rung .bought-tag{color:var(--good); font-size:.72rem; font-weight:600; white-space:nowrap;}
.summary-row{display:flex; gap:.75rem; flex-wrap:wrap; margin-bottom:1.75rem;}
.stat{
  background:var(--surface); border:1px solid var(--border); border-radius:12px;
  padding:.85rem 1.1rem; min-width:150px; flex:1;
}
.stat .n{font-family:var(--font-display); font-size:1.7rem; font-variant-numeric:tabular-nums; line-height:1;}
.stat .l{color:var(--text-muted); font-size:.78rem; text-transform:uppercase; letter-spacing:.04em; margin-top:.3rem;}
.stat.hot .n{color:var(--accent);}
.tier-section{margin-bottom:2.2rem;}
.tier-head{
  display:flex; align-items:baseline; gap:.6rem; margin-bottom:.7rem;
  border-bottom:1px solid var(--border); padding-bottom:.4rem;
}
.tier-head h2{font-family:var(--font-display); font-size:1.25rem; margin:0; font-weight:600;}
.tier-head .meta{color:var(--text-muted); font-size:.82rem;}
.cards{display:grid; grid-template-columns:repeat(auto-fill,minmax(320px,1fr)); gap:.9rem;}
.card{
  background:var(--surface); border:1px solid var(--border); border-radius:14px;
  padding:1rem 1.1rem; display:flex; flex-direction:column; gap:.6rem;
}
.card.has-open{border-color:var(--accent);}
.card-head{display:flex; justify-content:space-between; align-items:flex-start; gap:.5rem;}
.card-head .name{font-weight:600; font-size:1.02rem;}
.card-head .sub{color:var(--text-muted); font-size:.78rem;}
.price{font-family:var(--font-display); font-size:1.5rem; font-variant-numeric:tabular-nums;}
.price-date{color:var(--text-muted); font-size:.76rem;}
.live-tag{background:var(--good-soft); color:var(--good); border-radius:999px; padding:.05rem .4rem; font-size:.68rem; font-weight:700; margin-right:.35rem; text-transform:uppercase; letter-spacing:.03em;}
.pills{display:flex; gap:.4rem; flex-wrap:wrap;}
.pill{
  border-radius:999px; padding:.2rem .55rem; font-size:.74rem; font-weight:600;
  font-variant-numeric:tabular-nums; white-space:nowrap;
}
.pill.good{background:var(--good-soft); color:var(--good);}
.pill.bad{background:var(--bad-soft); color:var(--bad);}
.pill.neutral{background:var(--surface-2); color:var(--text-muted);}
.valuation-line{color:var(--text-muted); font-size:.74rem;}
.rungs{display:flex; flex-direction:column; gap:.35rem; margin-top:.15rem;}
.rung{
  display:flex; align-items:center; gap:.55rem; border:1px solid var(--border);
  border-radius:9px; padding:.4rem .55rem; font-size:.82rem; background:var(--surface-2);
}
.rung.open{border-color:var(--accent); background:var(--accent-soft);}
.rung.done{opacity:.55;}
.rung .lvl{font-variant-numeric:tabular-nums; font-weight:600; min-width:5.2rem;}
.rung .src{color:var(--text-muted); flex:1;}
.rung .amt{font-variant-numeric:tabular-nums; font-weight:600;}
.rung input[type=checkbox]{width:16px; height:16px; accent-color:var(--accent); cursor:pointer;}
.next-hint{color:var(--text-muted); font-size:.78rem; border-top:1px dashed var(--border); padding-top:.5rem;}
.ma-strip{display:flex; gap:.5rem; flex-wrap:wrap; font-size:.72rem; color:var(--text-muted); font-variant-numeric:tabular-nums;}
.ma-strip span b{color:var(--text);}
.err{color:var(--bad); font-size:.78rem;}
.section-title{font-family:var(--font-display); font-size:1.15rem; margin:2rem 0 .6rem; font-weight:600;}
.log-details > summary{cursor:pointer;}
table.log{width:100%; border-collapse:collapse; font-size:.85rem; background:var(--surface); border:1px solid var(--border); border-radius:10px; overflow:hidden;}
table.log th, table.log td{text-align:left; padding:.5rem .7rem; border-bottom:1px solid var(--border);}
table.log th{background:var(--surface-2); color:var(--text-muted); font-weight:600; font-size:.74rem; text-transform:uppercase; letter-spacing:.03em;}
table.log td{font-variant-numeric:tabular-nums;}
.empty-log{color:var(--text-muted); font-size:.85rem; padding:.8rem;}
.actions-bar{display:flex; gap:.6rem; align-items:center; margin:.6rem 0 1.2rem;}
button.export{
  background:var(--surface); border:1px solid var(--border); color:var(--text);
  border-radius:8px; padding:.45rem .85rem; font-size:.82rem; cursor:pointer; font-family:var(--font-body);
}
button.export:hover{border-color:var(--accent); color:var(--accent);}
footer{color:var(--text-muted); font-size:.76rem; margin-top:2.5rem; border-top:1px solid var(--border); padding-top:1rem;}
.assumptions{
  background:var(--surface); border:1px solid var(--border); border-radius:10px;
  padding:.8rem 1rem; font-size:.82rem; color:var(--text-muted); margin-bottom:1.5rem;
}
.assumptions b{color:var(--text);}
.pill.custom{background:var(--accent-soft); color:var(--accent);}
.rung.custom{border-color:var(--accent); background:var(--accent-soft);}
.rung.custom.done{opacity:.55;}
.rung.pending{opacity:.68; border-style:dashed;}
.rung .dist{color:var(--text-muted); font-size:.72rem; white-space:nowrap;}
.rung.live-hit{opacity:1; border-style:solid; border-color:var(--good); background:var(--good-soft);}
.rung .live-hit-tag{color:var(--good); font-size:.72rem; font-weight:700; white-space:nowrap;}
.live-status{color:var(--text-muted); font-size:.76rem; margin-left:.4rem;}
.live-status.err{color:var(--bad);}
.rung .confirmed-tag{color:var(--good); font-size:.72rem; white-space:nowrap; font-weight:600;}
.rung-wrap{display:flex; flex-direction:column; gap:.15rem;}
.note-input{
  width:100%; border:1px dashed var(--border); background:transparent; color:var(--text);
  border-radius:7px; padding:.3rem .5rem; font-size:.76rem; font-family:var(--font-body);
  box-sizing:border-box;
}
.note-input::placeholder{color:var(--text-muted);}
.note-input:focus{outline:none; border-color:var(--accent); border-style:solid;}
.card-sub-title{font-size:.72rem; color:var(--text-muted); text-transform:uppercase; letter-spacing:.04em; margin-top:.2rem;}
.tabs{display:flex; gap:.4rem; margin-bottom:1.5rem; border-bottom:1px solid var(--border);}
.tab-btn{
  background:none; border:none; color:var(--text-muted); font-family:var(--font-body); font-size:.9rem;
  font-weight:600; padding:.6rem .3rem; cursor:pointer; border-bottom:2px solid transparent; margin-bottom:-1px;
}
.tab-btn.active{color:var(--accent); border-bottom-color:var(--accent);}
.tabpanel{display:none;}
.tabpanel.active{display:block;}
.val-caption{color:var(--text-muted); font-size:.85rem; margin-bottom:1rem;}
.val-chart{background:var(--surface); border:1px solid var(--border); border-radius:12px; padding:1rem 1.1rem; margin-bottom:1.5rem;}
.val-row{display:flex; align-items:center; gap:.7rem; padding:.4rem 0; border-bottom:1px solid var(--border);}
.val-row:last-child{border-bottom:none;}
.val-label{width:130px; flex:0 0 130px; font-size:.82rem; overflow:hidden;}
.val-label b{display:block;}
.val-label span{color:var(--text-muted); font-size:.72rem;}
.val-track{flex:1; position:relative; height:22px; background:var(--surface-2); border-radius:4px; min-width:80px;}
.val-track .zero{position:absolute; left:50%; top:0; bottom:0; width:1px; background:var(--border);}
.val-bar{position:absolute; top:2px; bottom:2px; border-radius:3px;}
.val-bar.good{background:var(--good);}
.val-bar.bad{background:var(--bad);}
.val-pct{width:60px; flex:0 0 60px; text-align:right; font-variant-numeric:tabular-nums; font-weight:600; font-size:.84rem;}
.val-pct.good{color:var(--good);}
.val-pct.bad{color:var(--bad);}
.val-legend{display:flex; gap:1.2rem; font-size:.78rem; color:var(--text-muted); margin-top:.8rem; padding-top:.6rem; border-top:1px solid var(--border);}
.val-legend .sw{display:inline-block; width:10px; height:10px; border-radius:3px; margin-right:.35rem; vertical-align:middle;}
table.val-table{width:100%; border-collapse:collapse; font-size:.85rem; background:var(--surface); border:1px solid var(--border); border-radius:10px; overflow:hidden;}
table.val-table th, table.val-table td{text-align:right; padding:.5rem .7rem; border-bottom:1px solid var(--border);}
table.val-table th:first-child, table.val-table td:first-child{text-align:left;}
table.val-table th{background:var(--surface-2); color:var(--text-muted); font-weight:600; font-size:.74rem; text-transform:uppercase; letter-spacing:.03em;}
table.val-table td{font-variant-numeric:tabular-nums;}
table.val-table td.good{color:var(--good);}
table.val-table td.bad{color:var(--bad);}
</style>
</head>
<body>
<div class="wrap">
  <h1>DCA Alert Dashboard</h1>
  <div class="subtitle">Prices as of <b>__PRICE_DATE__</b>__LIVE_SNAPSHOT__ &middot; generated __GENERATED_AT__ &middot; fundamentals last refreshed <b>__FUND_DATE__</b></div>
  <div class="subtitle"><button class="export" id="refresh-prices-btn">Refresh live prices</button><button class="export" id="push-btn" hidden>Enable alerts</button><span class="live-status" id="live-status"></span><span class="live-status" id="push-status"></span></div>
  __STALE_BANNER__
  <div class="tabs">
    <button class="tab-btn active" data-tab="alerts">Alerts &amp; ladder</button>
    <button class="tab-btn" data-tab="valuation">Valuation overview</button>
  </div>
  <div class="tabpanel active" id="tab-alerts">
    __ORDER_SHEET__
    <div class="summary-row">
      <div class="stat hot"><div class="n">__OPEN_COUNT__</div><div class="l">open triggers</div></div>
      <div class="stat"><div class="n">__STOCK_COUNT__</div><div class="l">stocks tracked</div></div>
      <div class="stat"><div class="n">__STALE_COUNT__</div><div class="l">stale data</div></div>
    </div>
    __TIER_SECTIONS__
    <span class="next-hint" id="sync-status"></span>
    <!-- Collapsed by default (user, 2026-11-11); sync-status stays outside
         so a failed save is still visible with the log closed. -->
    <details class="log-details">
      <summary class="section-title">Action log</summary>
      <div class="actions-bar">
        <button class="export" id="export-btn">Export CSV</button>
        <button class="export" id="export-notes-btn">Backup my notes</button>
        <span class="next-hint" id="export-hint"></span>
      </div>
      <div id="log-wrap"><div class="empty-log">Nothing ticked yet.</div></div>
    </details>
  </div>
  <div class="tabpanel" id="tab-valuation">
    __VALUATION_TAB__
  </div>
  <footer>
    Ticks and notes both sync across your devices via small backend endpoints (no login -- anyone with this link can view or edit them). Rule assumptions that still need your confirmation are noted in <b>README.md</b> / <b>config/rules.yaml</b>.
  </footer>
</div>
<script>
const STATE = __STATE_JSON__;
const STORE_KEY = "moomooinvest-ticks-v1";
const TICKS_API = "/api/ticks";

document.querySelectorAll(".tab-btn").forEach(btn=>{
  btn.addEventListener("click", ()=>{
    document.querySelectorAll(".tab-btn").forEach(b=>b.classList.remove("active"));
    document.querySelectorAll(".tabpanel").forEach(p=>p.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById("tab-" + btn.dataset.tab).classList.add("active");
  });
});

// Ticks live server-side (via TICKS_API, backed by a small database) so a
// tick made on one device shows up on every other device -- localStorage is
// kept only as an instant-paint cache for while the fetch is in flight.
function loadTicksCache(){
  try { return JSON.parse(localStorage.getItem(STORE_KEY) || "{}"); } catch(e){ return {}; }
}
function saveTicksCache(t){ try { localStorage.setItem(STORE_KEY, JSON.stringify(t)); } catch(e){} }

let ticksLoaded = false;

function renderLog(){
  const ticks = loadTicksCache();
  const rows = Object.values(ticks).filter(r => r.kind !== "order").sort((a,b)=> (b.tickedAt||"").localeCompare(a.tickedAt||""));
  const wrap = document.getElementById("log-wrap");
  if(!rows.length){ wrap.innerHTML = '<div class="empty-log">Nothing ticked yet.</div>'; return; }
  let html = '<table class="log"><thead><tr><th>Ticked</th><th>Ticker</th><th>Tier</th><th>Rung</th><th>Level</th><th>Multiplier</th><th>Amount</th><th>First hit</th></tr></thead><tbody>';
  for(const r of rows){
    html += `<tr><td>${r.tickedAt ? r.tickedAt.slice(0,16).replace('T',' ') : ''}</td><td>${r.ticker}</td><td>${r.tier}</td><td>${r.source}</td><td>${r.level}</td><td>x${r.multiplier}</td><td>${r.amount}</td><td>${r.firstHit}</td></tr>`;
  }
  html += '</tbody></table>';
  wrap.innerHTML = html;
}

function confirmedLabel(iso){
  if(!iso) return "confirmed";
  const d = new Date(iso);
  if(isNaN(d)) return "confirmed";
  const today = new Date();
  const sameDay = d.toDateString() === today.toDateString();
  return sameDay ? "confirmed today" : "confirmed " + d.toISOString().slice(0,10);
}

// The top panel: one row per buying stock, saying which standing limit order
// to have at moomoo right now. It replaced the "reached but not ticked" list
// (2026-11-09): the user always skips the shallower of several reached
// rungs, so ticking to skip was noise, and they don't open the page daily, so
// the useful question is "what order should be sitting at the broker".
//
// Discipline it follows (the user's own rules):
//  - each rung buys at most once per refresh period, but several rungs can
//    buy within one period as price keeps falling -- so once an order's level
//    is reached, the row adds the NEXT lower rung to place;
//  - when price has fallen through several rungs since the last visit, only
//    the deepest one is offered (buy at market), never the shallower ones;
//  - levels can move (low-zone mode, a period reset), so a placed order whose
//    level drifted more than ORDER_AMEND_PCT is flagged to amend.
// Rung data comes from the server (data-plan); placed marks and buys come
// from the synced tick store, so every device agrees.
const CURRENCY = "__CURRENCY__";
const ORDER_AMEND_PCT = __ORDER_AMEND_PCT__;

function findRungCheckbox(id){
  for(const cb of document.querySelectorAll('input[type=checkbox][data-id]')){
    if(cb.dataset.id === id) return cb;
  }
  return null;
}

// The live price of a card: what the last quote refresh set, else the price
// the page was built with.
function cardPrice(ticker){
  const card = document.querySelector('.card[data-ticker="' + ticker + '"]');
  if(!card) return NaN;
  const live = parseFloat(card.dataset.live);
  return isFinite(live) ? live : parseFloat(card.dataset.price);
}

function fmtAmt(v){
  return CURRENCY + ' ' + Number(v || 0).toLocaleString("en-US", {maximumFractionDigits: 0});
}

// Same id the card's checkbox (server-rendered or live-injected) carries.
function planTickId(ticker, r){
  return ticker + "|" + r.id + "|" + (r.hit || etDateStr());
}

// The session a placed order was reached in: the first one, from the day it
// was placed, whose low is at or below its price -- or null. `lows` is
// {date: low} per regular session, `extLows` the same for pre-market and
// after-hours (orders fill there too), `low`/`liveDate` the live quote's.
// A session already over when you placed the order can't have filled it.
// Looking at prices rather than at which rungs fired is the point: ladders
// are rebuilt every period, and a fill from last week must not be forgotten
// with last week's ladder. Mirrored in api/notify.js.
function findFill(mark, plan, low, liveDate){
  const placed = new Date(mark.placedAt || 0);
  const day = etDateStr(placed);
  const hour = +new Intl.DateTimeFormat("en-US", {timeZone: "America/New_York", hour: "numeric", hourCycle: "h23"}).format(placed);
  const counts = d => (d > day || (d === day && hour < 16)) && d > (mark.notFilledThrough || "");
  const lows = plan.lows || {}, ext = plan.extLows || {};
  for(const d of [...new Set([...Object.keys(lows), ...Object.keys(ext)])].sort()){
    if(!counts(d)) continue;
    if(lows[d] <= mark.level) return {date: d, low: lows[d]};
    if(d > day && ext[d] <= mark.level) return {date: d, low: ext[d], ext: true};
  }
  if(isFinite(low) && low <= mark.level && counts(liveDate)) return {date: liveDate, low};
  return null;
}

function orderState(plan, price, ticks, dayLow, liveDate){
  const live = isFinite(price);
  const low = live && isFinite(dayLow) ? Math.min(dayLow, price) : price;
  const below = (rungs, lvl) => rungs.filter(r => r.level < lvl * (1 - 1e-9));

  // What you already did this period, read from your own records rather than
  // from rung ids (ids get reused by next period's ladder at other prices).
  // Every buy or skip recorded for this stock since the period started sets
  // a floor: rungs at or above it are used or skipped, the user's rule.
  const usedLevels = Object.values(ticks)
    .filter(e => e && e.kind !== "order" && e.ticker === plan.ticker && (e.firstHit || "") >= plan.start)
    .map(e => parseFloat(e.level)).filter(isFinite);

  // Your placed order is a fixed price at the broker, good until it fills:
  // it filled in the first session since you placed it whose low reached
  // THAT price. A fill belongs to the period it happened in.
  const mark = ticks["order|" + plan.ticker] || null;
  const fill = mark ? findFill(mark, plan, low, liveDate) : null;
  let filled = null;
  if(fill){
    filled = {id: "order-" + mark.level, level: mark.level, mult: mark.mult, amount: mark.amount,
              source: "your limit order", hit: fill.date, low: fill.low, ext: fill.ext};
    if(fill.date >= plan.start) usedLevels.push(mark.level);
  }
  // A rung within ORDER_AMEND_PCT of a level you already used is the same
  // level, not a deeper one.
  const apart = 1 - ORDER_AMEND_PCT / 100;
  const floor = usedLevels.length ? Math.min(...usedLevels) * apart : Infinity;
  const avail = below(plan.rungs, floor);   // highest first

  // Price is at or below a rung right now: offer the deepest such one.
  const under = live ? avail.filter(r => price <= r.level) : [];
  const buyNow = under.length ? under[under.length - 1] : null;
  // Touched today and bounced: the dip reached it but price is back above.
  const dipped = !buyNow && live ? avail.filter(r => r.level < price && low <= r.level) : [];
  const touched = dipped.length ? dipped[dipped.length - 1] : null;

  const ceiling = buyNow ? buyNow.level : touched ? touched.level : (live ? price : Infinity);
  const open = below(avail, ceiling);
  let next = open[0] || null;

  // A placed order stays the instruction. The panel only asks you to move
  // it when the ladder now wants it meaningfully LOWER -- never higher: a
  // higher limit buys higher, which is the opposite of what you're doing.
  let order = next, moved = false, keep = false;
  if(mark && !filled && next){
    if(next.level < mark.level * (1 - ORDER_AMEND_PCT / 100)){
      moved = true;
    } else {
      keep = true;
      order = {id: mark.rungId, level: mark.level, mult: mark.mult, amount: mark.amount,
               source: mark.source, fired: false};
    }
  }
  const then = order ? below(avail, order.level * apart)[0] || null : null;
  return {next: order, ladderNext: next, then, mark, filled, buyNow, touched, low, moved, keep};
}

function buyEntry(plan, r){
  return {
    ticker: plan.ticker, tier: plan.tier, source: r.source, level: String(r.level),
    multiplier: String(r.mult), amount: String(r.amount), firstHit: r.hit || etDateStr(),
    tickedAt: new Date().toISOString(),
  };
}

function skipEntry(plan, r){
  return {...buyEntry(plan, r), amount: "0", source: r.source + " (skipped)", skipped: true};
}

function markEntry(r){
  return {kind: "order", rungId: r.id, level: r.level, mult: r.mult, amount: r.amount,
          source: r.source, hit: r.hit || "", placedAt: new Date().toISOString()};
}

function writeTicks(changes){
  const ticks = loadTicksCache();
  for(const [id, entry] of changes){
    if(entry) ticks[id] = entry; else delete ticks[id];
    pushTick(id, entry).catch(()=>{
      setSyncStatus("Couldn't save that to the sync backend -- it's saved on this device only for now. Reload once it's back to retry.", "ticks");
    });
  }
  saveTicksCache(ticks);
  applyTicksToDom(ticks);
}

function line(cls, text, actions){
  return '<div class="o-line ' + cls + '"><span class="o-text">' + text + '</span>' +
    actions.map(([act, label]) => '<button type="button" class="o-btn" data-act="' + act + '">' + label + '</button>').join('') +
    '</div>';
}

function renderOrderSheet(ticks){
  const sheet = document.getElementById("order-sheet");
  if(!sheet) return;
  let todo = 0;

  // Sell targets reached and not yet done -- the only kind of row that is
  // not an order, kept here so the panel stays the one place to look.
  const sells = [...document.querySelectorAll('input[type=checkbox][data-id][data-kind="sell"]')]
    .filter(cb => !cb.checked);
  const sellBox = sheet.querySelector(".o-sells");
  if(sellBox){
    sellBox.innerHTML = sells.map(cb =>
      '<li data-goto="' + cb.dataset.ticker + '" data-sell-id="' + cb.dataset.id.replace(/"/g, '&quot;') + '">' +
        '<div class="o-head"><span class="o-tick">' + cb.dataset.ticker + '</span>' +
        '<span class="o-tier">' + (cb.dataset.tier || '') + '</span></div>' +
        line("sell", 'SELL at ' + fmtLivePrice(parseFloat(cb.dataset.level)) + ' &middot; ' + cb.dataset.source +
          ' &middot; now ' + fmtLivePrice(cardPrice(cb.dataset.ticker)), [["sold", "done"]]) +
      '</li>').join('');
    todo += sells.length;
  }

  sheet.querySelectorAll('li[data-plan]').forEach(li=>{
    const plan = JSON.parse(li.dataset.plan);
    const price = cardPrice(plan.ticker);
    const card = document.querySelector('.card[data-ticker="' + plan.ticker + '"]');
    const st = orderState(plan, price, ticks,
      card ? parseFloat(card.dataset.dayLow) : NaN, (card && card.dataset.liveDate) || etDateStr());
    const lines = [];

    if(st.buyNow){
      lines.push(line("now",
        'Price ' + fmtLivePrice(price) + ' is under ' + fmtLivePrice(st.buyNow.level) +
        ' (' + st.buyNow.source + (st.buyNow.hit ? ', reached ' + st.buyNow.hit : '') +
        ') &mdash; buy at market: <b>' + fmtAmt(st.buyNow.amount) + '</b>, or skip it and wait lower',
        [["bought", "bought"], ["skip-now", "skip"]]));
    }
    if(st.touched){
      lines.push(line("now",
        'Dipped to ' + fmtLivePrice(st.low) + ' today, through ' + fmtLivePrice(st.touched.level) +
        ' (' + st.touched.source + ', ' + fmtAmt(st.touched.amount) + '); now ' + fmtLivePrice(price) +
        ' &mdash; not bought. Buy anyway, or skip it and wait lower',
        [["bought-touched", "bought"], ["skip-touched", "skip"]]));
    }
    if(st.filled){
      lines.push(line("filled",
        '✓ Your ' + fmtLivePrice(st.filled.level) + ' order filled ' + st.filled.hit + ' (' + (st.filled.ext ? 'pre/after-hours ' : '') + 'low ' + fmtLivePrice(st.filled.low) +
        ')' + (st.filled.hit >= plan.start ? ' &mdash; counts as a buy this period' : ''),
        [["not-filled", "not filled"]]));
    }

    if(st.next){
      const dist = isFinite(price) ? ' <span class="o-dist">' + ((st.next.level - price) / price * 100).toFixed(1) + '%</span>' : '';
      const then = st.then ? ' <span class="o-then">then ' + fmtLivePrice(st.then.level) + '</span>' : '';
      const missed = st.next.fired ? ' <span class="o-then">reached ' + st.next.hit + ', not bought</span>' : '';
      const body = '<b>' + fmtLivePrice(st.next.level) + '</b> &middot; ' + fmtAmt(st.next.amount) +
        ' &middot; x' + st.next.mult + dist + then + missed;
      let cls, status, actions, order;
      if(st.filled){
        cls = "todo"; order = 'Place next: limit buy ' + body; status = "";
        actions = [["place", "placed"]];
      } else if(!st.mark){
        cls = "todo"; order = 'Place: limit buy ' + body; status = "not placed";
        actions = [["place", "placed"]];
      } else if(st.moved){
        cls = "amend"; order = 'Move your ' + fmtLivePrice(st.mark.level) + ' order down to ' + body;
        status = ""; actions = [["place", "moved"]];
      } else {
        cls = "placed"; order = 'Your order: limit buy ' + body; status = "placed ✓";
        actions = [["filled", "filled"], ["clear", "×"]];
      }
      lines.push(line(cls, order + (status ? ' <span class="o-status">' + status + '</span>' : ''), actions));
    } else {
      lines.push(line("placed", "No lower rung left this period.", []));
    }

    const needs = !!(st.buyNow || st.touched || st.filled || !st.mark || st.moved);
    if(needs) todo++;
    li.classList.toggle("needs", needs);
    li.querySelector(".o-lines").innerHTML = lines.join('');
    li._state = st;
    li._plan = plan;
  });

  const h = sheet.querySelector("h2");
  if(h) h.textContent = todo ? todo + " to act on — orders to keep at moomoo" : "All set — orders to keep at moomoo";
  sheet.classList.toggle("clear", !todo);
}

document.addEventListener("click", (e)=>{
  const btn = e.target.closest('#order-sheet .o-btn');
  if(btn){
    const li = btn.closest("li");
    const act = btn.dataset.act;
    if(act === "sold"){
      const cb = findRungCheckbox(li.dataset.sellId);
      if(cb){ cb.checked = true; onToggle(cb); }
      return;
    }
    const plan = li._plan, st = li._state;
    if(!plan || !st) return;
    const key = "order|" + plan.ticker;
    const changes = [];
    if(act === "bought"){
      changes.push([planTickId(plan.ticker, st.buyNow), buyEntry(plan, st.buyNow)]);
    } else if(act === "bought-touched"){
      changes.push([planTickId(plan.ticker, st.touched), buyEntry(plan, st.touched)]);
    } else if(act === "skip-now"){
      changes.push([planTickId(plan.ticker, st.buyNow), skipEntry(plan, st.buyNow)]);
    } else if(act === "skip-touched"){
      changes.push([planTickId(plan.ticker, st.touched), skipEntry(plan, st.touched)]);
    } else if(act === "place"){
      // Placing the next order after a fill also records that fill as a buy.
      if(st.filled && !loadTicksCache()[planTickId(plan.ticker, st.filled)]){
        changes.push([planTickId(plan.ticker, st.filled), buyEntry(plan, st.filled)]);
      }
      changes.push([key, markEntry(st.next)]);
    } else if(act === "filled" && st.mark){
      // Record the buy at the price you placed, not at whatever the rung it
      // came from says today.
      const r = {id: "order-" + st.mark.level, level: st.mark.level, mult: st.mark.mult,
                 amount: st.mark.amount, source: "your limit order", hit: ""};
      changes.push([planTickId(plan.ticker, r), buyEntry(plan, r)]);
      changes.push([key, null]);
    } else if(act === "not-filled" && st.filled){
      // The broker says otherwise (a bad print, an order that wasn't in yet):
      // keep the order standing and only look at sessions after this one.
      changes.push([key, {...st.mark, notFilledThrough: st.filled.hit}]);
    } else if(act === "clear"){
      changes.push([key, null]);
    }
    if(changes.length) writeTicks(changes);
    return;
  }
  // Anywhere else on a row: jump to that stock's card, where the whole
  // ladder (including the rungs after "then") is listed.
  const li = e.target.closest('#order-sheet li[data-goto]');
  if(!li) return;
  const card = document.querySelector('.card[data-ticker="' + li.dataset.goto + '"]');
  if(card) card.scrollIntoView({behavior: "smooth", block: "center"});
});

function applyTicksToDom(ticks){
  document.querySelectorAll('input[type=checkbox][data-id]').forEach(cb=>{
    const entry = ticks[cb.dataset.id];
    cb.checked = !!entry;
    const rungEl = cb.closest(".rung");
    if(rungEl){ rungEl.classList.toggle("done", !!entry); }
  });
  document.querySelectorAll('.confirmed-tag').forEach(tag=>{
    const id = tag.dataset.confirmFor;
    const entry = ticks[id];
    tag.textContent = !entry ? "" :
      entry.skipped ? "skipped (bought a deeper rung)" : ("✓ " + confirmedLabel(entry.tickedAt));
  });
  renderLog();
  renderOrderSheet(ticks);
}

// Ticks and notes sync independently -- keep their statuses separate so
// one channel succeeding doesn't silently clobber the other's error.
const syncStatusByChannel = {ticks: "", notes: ""};
function setSyncStatus(msg, channel){
  syncStatusByChannel[channel || "ticks"] = msg || "";
  const el = document.getElementById("sync-status");
  if(el) el.textContent = [syncStatusByChannel.ticks, syncStatusByChannel.notes].filter(Boolean).join(" ");
}

async function fetchTicks(){
  const res = await fetch(TICKS_API, {method: "GET"});
  if(!res.ok) throw new Error("bad status " + res.status);
  return res.json();
}

async function pushTick(id, entry){
  const res = await fetch(TICKS_API, {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify(entry ? {id, entry} : {id, remove: true}),
  });
  if(!res.ok) throw new Error("bad status " + res.status);
  return res.json();
}

async function syncTicksFromServer(){
  try {
    const ticks = await fetchTicks();
    saveTicksCache(ticks);
    applyTicksToDom(ticks);
    ticksLoaded = true;
    setSyncStatus("", "ticks");
  } catch(e){
    setSyncStatus("Couldn't reach the tick sync backend -- showing this device's last known state.", "ticks");
  }
}

function onToggle(cb){
  const ticks = loadTicksCache();
  const id = cb.dataset.id;
  let entry = null;
  if(cb.checked){
    entry = {
      ticker: cb.dataset.ticker, tier: cb.dataset.tier, source: cb.dataset.source,
      level: cb.dataset.level, multiplier: cb.dataset.multiplier, amount: cb.dataset.amount,
      firstHit: cb.dataset.firsthit, tickedAt: new Date().toISOString()
    };
    ticks[id] = entry;
  } else {
    delete ticks[id];
  }
  saveTicksCache(ticks);
  applyTicksToDom(ticks);
  pushTick(id, entry).catch(()=>{
    setSyncStatus("Couldn't save that tick to the sync backend -- it's saved on this device only for now. Reload once it's back to retry.", "ticks");
  });
}

document.addEventListener("change", (e)=>{
  if(e.target.matches('input[type=checkbox][data-id]')) onToggle(e.target);
});

function applyStoredTicks(){
  // Instant paint from the local cache while the network fetch is in
  // flight; syncTicksFromServer() overwrites this once it lands.
  applyTicksToDom(loadTicksCache());
}

async function exportCsv(){
  const ticks = Object.values(loadTicksCache()).filter(r => r.kind !== "order");
  const header = "tickedAt,ticker,tier,source,level,multiplier,amount,firstHit";
  const lines = [header, ...ticks.map(r=>[r.tickedAt,r.ticker,r.tier,r.source,r.level,r.multiplier,r.amount,r.firstHit].map(v=>`"${String(v??'').replace(/"/g,'""')}"`).join(","))];
  const csv = lines.join("\n");
  const downloads = (window.claude && window.claude.use) ? await window.claude.use("downloads") : null;
  if(downloads){
    try {
      await downloads.save({filename: "moomooinvest-action-log.csv", data: csv});
      document.getElementById("export-hint").textContent = "Saved.";
      return;
    } catch(e){ /* fall through to clipboard fallback */ }
  }
  try {
    await navigator.clipboard.writeText(csv);
    document.getElementById("export-hint").textContent = "Downloads unavailable here — copied CSV to clipboard instead.";
  } catch(e){
    document.getElementById("export-hint").textContent = "Could not export automatically — open browser console to copy STATE/localStorage manually.";
  }
}
document.getElementById("export-btn").addEventListener("click", exportCsv);

// Notes sync server-side too, same pattern as ticks (api/notes.js backed
// by the same database) -- localStorage is just the instant-paint cache.
const NOTES_KEY = "moomooinvest-rung-notes-v1";
const NOTES_API = "/api/notes";
function loadNotesCache(){ try { return JSON.parse(localStorage.getItem(NOTES_KEY) || "{}"); } catch(e){ return {}; } }
function saveNotesCache(n){ try { localStorage.setItem(NOTES_KEY, JSON.stringify(n)); } catch(e){} }

function applyNotesToDom(notes){
  document.querySelectorAll('.note-input').forEach(inp=>{
    const key = inp.dataset.noteKey;
    if(Object.prototype.hasOwnProperty.call(notes, key)){
      if(document.activeElement !== inp){ inp.value = notes[key]; }
    }
  });
}

function applyStoredNotes(){
  // Instant paint from the local cache while the network fetch is in
  // flight; syncNotesFromServer() overwrites this once it lands.
  applyNotesToDom(loadNotesCache());
}

async function fetchNotes(){
  const res = await fetch(NOTES_API, {method: "GET"});
  if(!res.ok) throw new Error("bad status " + res.status);
  return res.json();
}

async function pushNote(key, text){
  const res = await fetch(NOTES_API, {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({key, text}),
  });
  if(!res.ok) throw new Error("bad status " + res.status);
  return res.json();
}

async function syncNotesFromServer(){
  try {
    const notes = await fetchNotes();
    saveNotesCache(notes);
    applyNotesToDom(notes);
    setSyncStatus("", "notes");
  } catch(e){
    setSyncStatus("Couldn't reach the notes sync backend -- showing this device's last known state.", "notes");
  }
}

document.addEventListener("change", (e)=>{
  if(!e.target.matches('.note-input')) return;
  const notes = loadNotesCache();
  const key = e.target.dataset.noteKey;
  const val = e.target.value.trim();
  if(val){ notes[key] = val; } else { delete notes[key]; }
  saveNotesCache(notes);
  pushNote(key, val).catch(()=>{
    setSyncStatus("Couldn't save that note to the sync backend -- it's saved on this device only for now. Reload once it's back to retry.", "notes");
  });
});

async function exportNotes(){
  const rows = [];
  document.querySelectorAll('.note-input').forEach(inp=>{
    const val = inp.value.trim();
    if(!val) return;
    const card = inp.closest('.card');
    const ticker = card ? card.dataset.ticker : '';
    const rungEl = inp.closest('.rung');
    const lvl = rungEl ? (rungEl.querySelector('.lvl')?.textContent || '') : '';
    const src = rungEl ? (rungEl.querySelector('.src')?.textContent || '') : '';
    rows.push({ticker, key: inp.dataset.noteKey, level: lvl, source: src, note: val});
  });
  let md = "# My rung notes -- moomooinvest\n\n";
  md += "Exported " + new Date().toISOString() + " -- a local backup copy only. Notes already sync live across your devices via the notes backend; you don't need this file for that.\n\n";
  if(!rows.length){
    md += "_(no notes yet -- type into any rung's note field on the dashboard, then re-download)_\n";
  }
  for(const r of rows){
    md += `## ${r.ticker} -- ${r.source} @ ${r.level}\n`;
    md += `(key: \`${r.key}\`)\n\n${r.note}\n\n`;
  }
  const downloads = (window.claude && window.claude.use) ? await window.claude.use("downloads") : null;
  if(downloads){
    try {
      await downloads.save({filename: "moomooinvest-rung-notes.md", data: md});
      document.getElementById("export-hint").textContent = "Saved.";
      return;
    } catch(e){ /* fall through to clipboard fallback */ }
  }
  try {
    await navigator.clipboard.writeText(md);
    document.getElementById("export-hint").textContent = "Downloads unavailable here — copied notes to clipboard instead.";
  } catch(e){
    document.getElementById("export-hint").textContent = "Could not export automatically — open browser console to copy notes manually.";
  }
}
document.getElementById("export-notes-btn").addEventListener("click", exportNotes);

// ---------------------------------------------------------------------------
// Live prices.
//
// data/state.json only ever holds the daily close plus, at best, one
// intraday snapshot whenever GitHub got round to running the cron. /api/quote
// fetches real quotes server-side on demand, so opening this page during the
// session shows a price seconds old rather than hours.
//
// Display only: the MA ladder levels and which rungs have officially "fired"
// are still decided by run_check.py off the daily close. What updates here is
// the price shown, the distance to each pending rung, and a "hit now" flag on
// any pending rung the live price has already reached.
const QUOTE_API = "/api/quote";
const LIVE_REFRESH_MS = 60000;

function nyNow(){
  const parts = {};
  const fmt = new Intl.DateTimeFormat("en-US", {
    timeZone: "America/New_York", weekday: "short",
    hour: "2-digit", minute: "2-digit", hourCycle: "h23",
  });
  for(const part of fmt.formatToParts(new Date())) parts[part.type] = part.value;
  return parts;
}

// Market holidays aren't tracked -- on one the quote just repeats the previous
// session's last print, same as the rest of the page would show anyway.
function marketOpenNow(){
  const p = nyNow();
  if(p.weekday === "Sat" || p.weekday === "Sun") return false;
  const mins = (parseInt(p.hour, 10) % 24) * 60 + parseInt(p.minute, 10);
  return mins >= 570 && mins <= 960;  // 09:30 - 16:00 ET
}

function fmtLivePrice(v){
  return "$" + v.toLocaleString("en-US", {minimumFractionDigits: 2, maximumFractionDigits: 2});
}

function etTimeLabel(iso){
  if(!iso) return "";
  return new Date(iso).toLocaleTimeString("en-US", {
    timeZone: "America/New_York", hour: "numeric", minute: "2-digit",
  }) + " ET";
}

function applyQuote(card, quote){
  const price = quote && quote.price;
  if(typeof price !== "number" || !isFinite(price)) return;

  card.dataset.live = String(price);
  // The session the quote (and its day low) belongs to: before the open and
  // on weekends that is the previous one, not today.
  if(quote.at) card.dataset.liveDate = etDateStr(new Date(quote.at));
  if(typeof quote.dayLow === "number" && isFinite(quote.dayLow)) card.dataset.dayLow = String(quote.dayLow);
  const priceEl = card.querySelector(".price");
  if(priceEl) priceEl.textContent = fmtLivePrice(price);

  const sub = card.querySelector(".price-sub");
  if(sub){
    const close = parseFloat(card.dataset.close);
    const closeLine = isFinite(close)
      ? '<div class="price-date" style="opacity:.65">close ' + fmtLivePrice(close) +
        " &middot; " + (card.dataset.closeDate || "-") + "</div>"
      : "";
    sub.innerHTML = '<div class="price-date"><span class="live-tag">live</span>' +
      etTimeLabel(quote.at) + "</div>" + closeLine;
  }

  card.querySelectorAll(".rung[data-level]").forEach((rung) => {
    // Rungs already fired this period keep whatever run_check.py decided;
    // re-labelling them from a live price would contradict the stored state.
    if(rung.dataset.open === "1") return;
    const level = parseFloat(rung.dataset.level);
    if(!isFinite(level)) return;

    const dist = rung.querySelector(".dist");
    if(dist){
      const pct = (level - price) / price * 100;
      dist.textContent = (pct >= 0 ? "+" : "") + pct.toFixed(1) + "% away";
    }

    // Mirrored for sells: a buy is available at or below its level, a sell
    // at or above it.
    const hit = rung.dataset.kind === "sell" ? price >= level : price <= level;
    rung.classList.toggle("live-hit", hit);
    let tag = rung.querySelector(".live-hit-tag");
    if(hit && !tag){
      tag = document.createElement("span");
      tag.className = "live-hit-tag";
      tag.textContent = rung.dataset.kind === "sell" ? "sell now" : "hit now";
      rung.appendChild(tag);
    }else if(!hit && tag){
      tag.remove();
    }
    syncLiveCheckbox(card, rung, hit);
  });
}

// A rung the live price has reached needs a checkbox you can actually tick.
//
// The daily run only fires rungs against the closing price, so without this
// a level touched at 10am that recovers by 4pm never becomes tickable at
// all -- and even one that does hold only gets its checkbox hours later,
// after the close. You buy during the session, so the box has to exist
// during the session.
//
// The id is built the same way the server builds it --
// ticker|rung-id|trading-date -- so when tonight's run fires this rung with
// first_hit_date set to the same date, the server-rendered checkbox inherits
// the tick and the ✓ simply stays put. Nothing needs reconciling.
//
// Only while the market is open: outside the session "today in New York"
// may not be a trading day, and an id carrying a non-trading date would
// never be matched by a later run.
function etDateStr(when){
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "America/New_York", year: "numeric", month: "2-digit", day: "2-digit",
  }).format(when || new Date());
}

// Keep a rung's checkbox in step with the live price.
//
// A buy is only available while price is at or below the level, so that is
// exactly when the box exists. Above it there is nothing to act on and the
// row falls back to a pending preview. When price returns to the level the
// box comes back -- pinned to the period's first_hit_date, so a tick made
// the first time is still attached and the row reappears already confirmed
// rather than inviting a second buy into the same level.
function rungTickId(card, rung){
  const firstHit = rung.dataset.firsthit || etDateStr();
  return card.dataset.ticker + "|" + rung.dataset.rungId + "|" + firstHit;
}

// `when` is null to remove the marker, or a date string to show it. An
// empty string still shows it, just without a date -- a rung first hit
// intraday has no server-side date yet, and losing the marker in that case
// is exactly the double-buy this is meant to prevent.
function setBoughtMarker(rung, when){
  let tag = rung.querySelector(".bought-tag");
  if(when === null || when === undefined){
    if(tag) tag.remove();
    return;
  }
  if(!tag){
    tag = document.createElement("span");
    tag.className = "bought-tag";
    rung.appendChild(tag);
  }
  // Sell targets never reset on a period boundary, so "this period" would be
  // wrong for them.
  const what = rung.dataset.kind === "sell" ? "✓ already sold" : "✓ already bought this period";
  tag.textContent = what + (when ? " (" + when + ")" : "");
}

let liveCheckboxAdded = false;
function syncLiveCheckbox(card, rung, hit){
  let cb = rung.querySelector('input[type=checkbox][data-id]');

  if(hit){
    setBoughtMarker(rung, null);
    rung.classList.remove("pending");
    if(cb) return;
    // A rung carrying period memory already has its id fixed, so it can
    // come back at any hour. A brand-new hit has to mint one from today's
    // date, which is only meaningful during the session -- outside it,
    // "today in New York" may not be a trading day and the id would never
    // match what a later run renders.
    if(!rung.dataset.firsthit && !marketOpenNow()) return;
    const id = rungTickId(card, rung);
    cb = document.createElement("input");
    cb.type = "checkbox";
    cb.dataset.liveInjected = "1";
    cb.dataset.id = id;
    cb.dataset.ticker = card.dataset.ticker;
    cb.dataset.tier = card.dataset.tier || "";
    cb.dataset.source = rung.dataset.source || "";
    cb.dataset.level = rung.dataset.level || "";
    cb.dataset.multiplier = rung.dataset.multiplier || "";
    cb.dataset.amount = rung.dataset.amount || "";
    // Without this a live-injected sell would be filed as a buy by the
    // summary, showing an SGD amount it does not have.
    cb.dataset.kind = rung.dataset.kind || "buy";
    cb.dataset.firsthit = rung.dataset.firsthit || etDateStr();
    rung.insertBefore(cb, rung.firstChild);

    const tag = document.createElement("span");
    tag.className = "confirmed-tag";
    tag.dataset.confirmFor = id;
    tag.dataset.liveInjected = "1";
    rung.appendChild(tag);
    liveCheckboxAdded = true;
    return;
  }

  // Price has risen back above this level.
  if(cb){
    cb.remove();
    const tag = rung.querySelector(".confirmed-tag");
    if(tag) tag.remove();
  }
  rung.classList.add("pending");
  rung.classList.remove("done");
  // The tick itself is never deleted -- only its row. Surfacing it as a
  // marker is what tells you the level was already taken this period if
  // price comes back down to it.
  const ticks = loadTicksCache();
  const entry = ticks[rungTickId(card, rung)];
  setBoughtMarker(rung, entry ? (rung.dataset.firsthit || entry.firstHit || "") : null);
}

function setLiveStatus(msg, isError){
  const el = document.getElementById("live-status");
  if(!el) return;
  el.textContent = msg || "";
  el.classList.toggle("err", !!isError);
}

let liveRefreshInFlight = false;
async function refreshLivePrices(manual){
  if(liveRefreshInFlight) return;
  const cards = [...document.querySelectorAll(".card[data-ticker]")];
  const tickers = [...new Set(cards.map((c) => c.dataset.ticker).filter(Boolean))];
  if(!tickers.length) return;

  liveRefreshInFlight = true;
  setLiveStatus("Fetching live prices…");
  try{
    const res = await fetch(QUOTE_API + "?tickers=" + encodeURIComponent(tickers.join(",")));
    if(!res.ok) throw new Error("quote endpoint returned " + res.status);
    const data = await res.json();
    const quotes = (data && data.quotes) || {};
    let applied = 0;
    for(const card of cards){
      const quote = quotes[card.dataset.ticker];
      if(quote){ applyQuote(card, quote); applied++; }
    }
    if(!applied) throw new Error("no quotes returned");
    // Rows may have gained or lost a checkbox; re-apply so checked state,
    // the "done" styling and the summary all match what is on screen now.
    liveCheckboxAdded = false;
    applyTicksToDom(loadTicksCache());
    const missing = tickers.length - applied;
    setLiveStatus(
      "Live as of " + new Date().toLocaleTimeString() +
      (missing ? " (" + missing + " stock(s) unavailable, showing their last close)" : ""),
      false
    );
  }catch(err){
    // Failure is not a broken page: every card still shows the committed
    // close from data/state.json, which is exactly the old behaviour.
    setLiveStatus(
      "Couldn't fetch live prices — showing the last close from the daily run." +
      (manual ? " (" + String((err && err.message) || err) + ")" : ""),
      true
    );
  }finally{
    liveRefreshInFlight = false;
  }
}

const refreshBtn = document.getElementById("refresh-prices-btn");
if(refreshBtn) refreshBtn.addEventListener("click", () => refreshLivePrices(true));

applyStoredTicks();
applyStoredNotes();
renderLog();
syncTicksFromServer();
syncNotesFromServer();

// One fetch on load whatever the clock says (outside the session it simply
// shows the last print, which is still more current than a day-old commit),
// then keep it ticking only while the market is actually open.
refreshLivePrices(false);
setInterval(() => { if(marketOpenNow()) refreshLivePrices(false); }, LIVE_REFRESH_MS);
// Coming back to a tab left open overnight should not keep showing yesterday.
document.addEventListener("visibilitychange", () => {
  if(!document.hidden) refreshLivePrices(false);
});

// Registering a service worker is what makes Chrome on Android offer "Install
// app" rather than only a plain home-screen shortcut. It deliberately never
// caches /api/*, so installing cannot cost you price freshness -- see sw.js.
// Failure is non-fatal: the page works identically without it.
if("serviceWorker" in navigator){
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").then(initPush).catch(() => {});
  });
}

// Push notifications: "Enable alerts" subscribes this device (api/push.js);
// api/notify.js then pushes when a rung or sell target is reached. Once on,
// the same button sends a test. On iPhone this only works from the app
// installed to the home screen; on Android, Chrome works either way.
function b64ToBytes(b64){
  const pad = "=".repeat((4 - b64.length % 4) % 4);
  const raw = atob((b64 + pad).replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from(raw, c => c.charCodeAt(0));
}

async function initPush(reg){
  const btn = document.getElementById("push-btn");
  const status = document.getElementById("push-status");
  if(!btn || !("PushManager" in window) || !("Notification" in window)) return;
  btn.hidden = false;
  const say = (t) => { if(status) status.textContent = t; };
  let sub = await reg.pushManager.getSubscription();
  const paint = () => { btn.textContent = sub ? "Send test alert" : "Enable alerts"; };
  paint();
  if(sub){
    // Re-save on every visit: cheap, and repairs a device the server dropped.
    fetch("/api/push", {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({subscription: sub.toJSON()})}).catch(() => {});
  }
  btn.addEventListener("click", async () => {
    try{
      if(sub){
        const r = await fetch("/api/push", {method: "POST", headers: {"Content-Type": "application/json"},
          body: JSON.stringify({test: true})});
        say(r.status === 429 ? "Wait a minute between tests." : r.ok ? "Test sent." : "Test failed.");
        return;
      }
      if(await Notification.requestPermission() !== "granted"){ say("Notifications are blocked for this site."); return; }
      const {publicKey} = await (await fetch("/api/push")).json();
      sub = await reg.pushManager.subscribe({userVisibleOnly: true, applicationServerKey: b64ToBytes(publicKey)});
      const r = await fetch("/api/push", {method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({subscription: sub.toJSON()})});
      say(r.ok ? "Alerts on for this device." : "Couldn't save the subscription.");
      paint();
    }catch(e){
      say("Couldn't enable alerts: " + (e && e.message || e));
    }
  });
}
</script>
</body>
</html>
"""


def fmt_money(v: float | None, currency: str) -> str:
    if v is None:
        return "-"
    return f"{currency} {v:,.2f}"


def fmt_price(v: float | None) -> str:
    if v is None:
        return "-"
    return f"${v:,.2f}"


def pill(text: str, cls: str) -> str:
    return f'<span class="pill {cls}">{text}</span>'


def html_escape(v: str) -> str:
    return (
        str(v)
        .replace("&", "&amp;")
        .replace('"', "&quot;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def render_rung(
    ticker: str,
    tier: str,
    rung: dict,
    is_open: bool,
    extra_cls: str = "",
    price: float | None = None,
    note: str | None = None,
) -> str:
    is_sell = bool(rung.get("is_sell"))
    status_cls = ("open " + extra_cls).strip() if is_open else extra_cls
    checkbox = ""
    confirmed_tag = ""
    if is_open:
        rid = f"{ticker}|{rung.get('id')}|{rung.get('first_hit_date','')}"
        checkbox = (
            f'<input type="checkbox" data-id="{rid}" data-ticker="{ticker}" data-tier="{tier}" '
            f'data-source="{rung.get("source")}" data-level="{rung.get("level")}" '
            f'data-multiplier="{rung.get("multiplier","-")}" data-amount="{rung.get("amount","")}" '
            f'data-kind="{"sell" if is_sell else "buy"}" '
            f'data-firsthit="{rung.get("first_hit_date","")}">'
        )
        confirmed_tag = f'<span class="confirmed-tag" data-confirm-for="{rid}"></span>'
    amt = f'{rung.get("amount"):,.0f}' if rung.get("amount") is not None else ""
    if is_sell:
        mult_txt = "sell"
    else:
        mult_txt = f'x{rung.get("multiplier")}' if rung.get("multiplier") is not None else "your target"
    dist_html = ""
    if not is_open and price and rung.get("level"):
        dist = (rung["level"] - price) / price * 100
        dist_html = f'<span class="dist">{dist:+.1f}% away</span>'
    note_key = f"{ticker}|{rung.get('id')}"
    note_input = (
        f'<input type="text" class="note-input" data-note-key="{html_escape(note_key)}" '
        f'value="{html_escape(note or "")}" placeholder="add a note: target price / reasoning...">'
    )
    return (
        f'<div class="rung-wrap">'
        # data-level / data-open let the live-price refresher recompute
        # "% away" and flag a rung the live price has reached, without
        # re-rendering the card.
        f'<div class="rung {status_cls}" data-level="{rung.get("level", "")}" '
        f'data-open="{1 if is_open else 0}" data-rung-id="{html_escape(rung.get("id", ""))}" '
        f'data-source="{html_escape(rung.get("source", ""))}" '
        f'data-multiplier="{rung.get("multiplier", "")}" '
        f'data-amount="{rung.get("amount", "")}" '
        f'data-kind="{"sell" if is_sell else "buy"}" '
        f'data-firsthit="{rung.get("first_hit_date", "") or ""}">{checkbox}'
        f'<span class="lvl">{fmt_price(rung.get("level"))}</span>'
        f'<span class="src">{rung.get("source")}</span>'
        f'<span class="amt">{mult_txt}{" &middot; " + amt if amt else ""}</span>'
        f"{dist_html}{confirmed_tag}"
        f"</div>"
        f"{note_input}"
        f"</div>"
    )


def live_trade_date(s: dict) -> str:
    """The trading date a hit discovered right now belongs to.

    With a live intraday price that is today in New York; otherwise it is the
    date of the close the ladder was last evaluated against. Tick ids embed
    this, and the browser derives the same value, so an intraday tick and the
    evening run's checkbox end up with the identical id.
    """
    stamp = s.get("intraday_price_at")
    if stamp:
        try:
            return dt.datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(NY).date().isoformat()
        except ValueError:
            pass
    return s.get("price_date") or ""


def rungs_to_show(s: dict, base_amount: float | None) -> list[dict]:
    """Every rung worth a row on this card, deduped, shallowest first.

    Three sources, in priority order: this period's frozen ladder, any
    below-ladder cascade step today's price has reached, and any rung with
    period memory -- one that fired earlier this period. That last source is
    what stops a level you already bought from vanishing off the card once
    price recovers past it, which is the whole point of keeping the memory.
    """
    rows: dict[str, dict] = {}
    for group in ("ladder", "full_ladder_today", "fired_this_period"):
        for rung in s.get(group) or []:
            rows.setdefault(rung["id"], dict(rung))

    # first_hit_date is the period memory and always wins: it fixes the tick
    # id for the whole period, so a rung that goes away and comes back is
    # still the same checkbox.
    for fired in s.get("fired_this_period") or []:
        if fired.get("first_hit_date") and fired["id"] in rows:
            rows[fired["id"]]["first_hit_date"] = fired["first_hit_date"]

    out = sorted((r for r in rows.values() if r.get("level") is not None),
                 key=lambda r: -r["level"])
    for rung in out:
        if base_amount is not None and rung.get("multiplier") is not None:
            rung["amount"] = round(base_amount * rung["multiplier"], 2)
    return out


PERIOD_WORDS = {"weekly": "week", "biweekly": "2 weeks", "monthly": "month"}


def next_reset(period: dict) -> str:
    """The date this stock's ladder rebuilds (start of its next period)."""
    start = period.get("start_date")
    if not start:
        return "-"
    d = dt.date.fromisoformat(start)
    if period.get("type") == "weekly":
        return (d + dt.timedelta(days=7)).isoformat()
    if period.get("type") == "biweekly":
        return (d + dt.timedelta(days=14)).isoformat()
    return (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1).isoformat()


def order_plan(ticker: str, s: dict, rules: dict) -> dict | None:
    """Every rung of this period, highest first, for the browser to pick the
    standing order from (renderOrderSheet).

    The ladder plus its drop cascade projected well below today's price, with
    the same ids and levels run_check would give them, so a fill the evening
    run later sees lines up with the order the page suggested.
    """
    tier_cfg = rules.get("tiers", {}).get(s.get("tier")) or {}
    base = tier_cfg.get("base_amount")
    ladder = s.get("ladder") or []
    price = s.get("display_price") or s.get("price")
    if not s.get("buy_enabled", True) or base is None or not ladder or not price:
        return None
    guard = s.get("trend_guard") or {}
    step = (guard.get("drop_step_pct") if guard.get("active") else None) \
        or (s.get("ladder_config") or {}).get("drop_step_pct") or rules["drop_step_pct"]
    full = extend_with_drop_cascade(ladder, min(price, ladder[-1]["level"]) * 0.6,
                                    rules["cap_multiplier"], float(step))
    fired = {f["id"]: f for f in s.get("fired_this_period") or []}
    rows = {r["id"]: r for r in full}
    for f in fired.values():  # a fired rung the ladder no longer lists
        rows.setdefault(f["id"], f)
    rungs = []
    for r in sorted(rows.values(), key=lambda r: -r["level"]):
        if r.get("multiplier") is None:
            continue
        hit = fired.get(r["id"], {}).get("first_hit_date") or ""
        rungs.append({
            "id": r["id"], "level": r["level"], "mult": r["multiplier"],
            "amount": round(base * r["multiplier"], 2), "source": r.get("source", ""),
            "fired": r["id"] in fired, "hit": hit,
        })
    period = s.get("period") or {}
    return {"ticker": ticker, "tier": s.get("tier"), "rungs": rungs,
            "refresh": period.get("type"), "start": period.get("start_date") or "",
            "reset": next_reset(period), "lows": s.get("daily_lows") or {},
            "extLows": s.get("extended_lows") or {}}


def export_plans(stocks_state: dict, stocks_cfg: dict, rules: dict) -> dict:
    """What api/notify.js needs to decide on a push notification, as a
    static file next to the page (dashboard/plans.json): each buying stock's
    rungs (same as the order panel's) and every stock's sell targets."""
    out = {}
    for ticker, cfg in stocks_cfg.items():
        s = stocks_state.get(ticker) or {}
        buying = (rules.get("tiers", {}).get(cfg.get("tier")) or {}).get("buy_enabled", True)
        plan = order_plan(ticker, s, rules) if buying else None
        fired_sell = {f["id"]: f.get("first_hit_date") for f in s.get("fired_sell") or []}
        sells = [
            {"id": r["id"], "level": r["level"], "source": r.get("source", ""), "hit": fired_sell.get(r["id"]) or ""}
            for r in s.get("sell_rungs_today") or []
        ]
        if not plan and not sells:
            continue
        out[ticker] = {
            "tier": cfg.get("tier"),
            "period": (s.get("period") or {}).get("key"),
            "start": (s.get("period") or {}).get("start_date") or "",
            "rungs": (plan or {}).get("rungs", []),
            "lows": (plan or {}).get("lows", {}),
            "extLows": (plan or {}).get("extLows", {}),
            "sells": sells,
        }
    return {"currency": rules.get("currency", "SGD"), "stocks": out}


LAST_PLANS: dict = {}


def render_order_sheet(stocks_state: dict, stocks_cfg: dict, rules: dict) -> str:
    """The top panel: which limit order each buying stock should have at
    moomoo right now. Rows are filled in by renderOrderSheet in the browser,
    because placed orders and buys live in the tick store, not in state.json.
    Prices are USD; amounts are the rule's SGD amounts (no FX in this system).
    """
    rows = []
    for tier in TIER_ORDER:
        if not (rules.get("tiers", {}).get(tier) or {}).get("buy_enabled", True):
            continue  # sell-only tier, even if state.json still predates the move
        for ticker in sorted(t for t, c in stocks_cfg.items() if c.get("tier") == tier):
            plan = order_plan(ticker, stocks_state.get(ticker) or {}, rules)
            if not plan:
                continue
            words = PERIOD_WORDS.get(plan["refresh"], plan["refresh"] or "period")
            rule = f'{plan["refresh"]}: each rung buys once per {words}, deeper rungs can buy again &middot; resets {plan["reset"]}'
            rows.append(
                f'<li data-goto="{ticker}" data-plan="{html_escape(json.dumps(plan))}">'
                f'<div class="o-head"><span class="o-tick">{ticker}</span><span class="o-tier">{plan["tier"]}</span>'
                f'<span class="o-rule">{rule}</span></div><div class="o-lines"></div></li>'
            )
    if not rows:
        return ""
    return (
        '<div class="order-sheet" id="order-sheet"><h2>Orders to keep at moomoo</h2>'
        '<div class="sum-sub">One GTC limit buy per stock at its next rung (USD). Tap <b>placed</b> once it is in. '
        'When price reaches it, the row moves on to the next lower rung; if price has dropped through several '
        'rungs, only the deepest is offered. Amber = level moved more than '
        f'{rules.get("order_amend_pct", 2.0):g}% from your order. Tap a row for the full ladder.</div>'
        f'<ul class="o-sells"></ul><ul>{"".join(rows)}</ul></div>'
    )


def render_card(ticker: str, s: dict, rules: dict, rung_notes: dict | None = None) -> str:
    tier = s.get("tier", "?")
    currency = rules.get("currency", "SGD")
    price = s.get("display_price", s.get("price"))
    fired = s.get("fired_this_period", []) or []
    tier_cfg = rules.get("tiers", {}).get(tier) or {}
    base_amount = tier_cfg.get("base_amount")
    is_single_trigger = len(tier_cfg.get("ma_ladder", [])) == 1
    has_open = len(fired) > 0
    ticker_notes = {
        normalize_rung_id(k): v for k, v in ((rung_notes or {}).get(ticker) or {}).items()
    }

    def note_for(rung_id):
        return ticker_notes.get(normalize_rung_id(rung_id))

    pills = []
    if not s.get("is_etf") and s.get("vs_target_pct") is not None:
        v = s["vs_target_pct"]
        cls = "good" if v > 0 else "bad"
        pills.append(pill(f'{v:+.1f}% vs target', cls))
    if not s.get("is_etf") and s.get("vs_fair_value_pct") is not None:
        v = s["vs_fair_value_pct"]
        cls = "good" if v > 0 else "bad"
        pills.append(pill(f'{v:+.1f}% vs fair value', cls))
    valuation_line = ""
    if not s.get("is_etf") and (s.get("target_price") is not None or s.get("fair_value") is not None):
        parts = []
        if s.get("target_price") is not None:
            parts.append(f"Target {fmt_price(s.get('target_price'))}")
        if s.get("fair_value") is not None:
            parts.append(f"Fair value {fmt_price(s.get('fair_value'))}")
        valuation_line = f'<div class="valuation-line">{" &middot; ".join(parts)}</div>'
    if s.get("clustered"):
        pills.append(pill("2+ MAs merged into one support", "neutral"))
    # Surface an active per-stock ladder override, so a ladder that doesn't
    # look like the tier's default has its reason visible on the card rather
    # than only in stocks.yaml.
    lcfg = s.get("ladder_config") or {}
    if lcfg.get("drop_step_pct") is not None and lcfg["drop_step_pct"] != rules.get("drop_step_pct"):
        pills.append(pill(f'{lcfg["drop_step_pct"]:g}% steps (not {rules.get("drop_step_pct"):g}%)', "neutral"))
    if lcfg.get("start_ma"):
        pills.append(pill(f'ladder starts at MA{lcfg["start_ma"]}', "neutral"))
    if lcfg.get("skip_top_rungs"):
        pills.append(pill(f'top {lcfg["skip_top_rungs"]} rung(s) skipped', "neutral"))
    # Downtrend guard: what this period's ladder was built under, and -- when
    # today's reading disagrees -- what the next refresh will switch to.
    guard_html = ""
    guard = s.get("trend_guard") or {}
    today = s.get("trend_today") or {}
    if s.get("buy_enabled", True) and (guard or today):
        if guard.get("active"):
            pills.append(pill("downtrend guard", "bad"))
            msg = (f'Downtrend at period start: ladder starts {guard["drop_step_pct"]:g}% below '
                   f'{fmt_price(guard["anchor"])} ({guard["anchor_source"]}) instead of at the MAs.')
            if today and not today.get("downtrend"):
                msg += " Downtrend no longer holds today &mdash; next refresh goes back to the normal rules."
        elif today.get("downtrend"):
            msg = (f'In a downtrend today (below MA{today["long_ma"]} and MA{today["short_ma"]}, '
                   f'MA{today["short_ma"]} {today["short_ma_slope_pct"]:+.1f}% over {today["slope_lookback"]} sessions) '
                   f'&mdash; if it still holds at the next refresh, that ladder starts below the market.')
        else:
            msg = ""
        if msg:
            guard_html = f'<div class="next-hint">{msg}</div>'
    low = s.get("low_zone") or {}
    if s.get("buy_enabled", True) and low:
        if any(r["id"].startswith("low-") for r in (s.get("ladder") or [])):
            pills.append(pill("low-zone mode", "custom"))
        low_msg = (f'Low-zone mode: rungs not reached yet are capped by the {low["lookback"]}-day low '
                   f'{fmt_price(low["recent_low"])} (rung 1 at most {fmt_price(low["rung1_cap"])}, rung 2 at most '
                   f'the low); a reached rung stays where it fired.')
        if low.get("dropped"):
            levels = ", ".join(fmt_price(d["level"]) for d in low["dropped"])
            low_msg += f' No longer offered (reached before this mode, above the low): {levels}.'
        guard_html += f'<div class="next-hint">{low_msg}</div>'
    custom_rungs = s.get("custom_rungs_today") or []
    if custom_rungs:
        pills.append(pill(f'{len(custom_rungs)} your target(s)', "custom"))
    if s.get("data_stale"):
        pills.append(pill("stale data", "bad"))

    # Always show the full planned ladder for this period -- fired rungs as
    # actionable/checkable, not-yet-fired rungs as a dashed "pending" preview
    # with their distance from the current price -- so the whole plan is
    # visible up front, not just what's already triggered.
    ladder = s.get("ladder", []) or []
    ladder_ids = {r["id"] for r in ladder}
    next_rung = s.get("next_rung")

    if not s.get("buy_enabled", True):
        # Held to sell out of, not to accumulate -- the sell section below is
        # the whole card.
        rungs_html = ""
    elif is_single_trigger:
        # T5/T9 are deliberately single-trigger: show just the one live
        # target (the MA level, or -- once that's fired -- wherever the
        # drop cascade currently sits) instead of every cascade step ever
        # fired, which used to blow the card up into a wall of rungs.
        if next_rung:
            note = note_for(next_rung["id"])
            preview = dict(next_rung)
            if base_amount is not None:
                preview["amount"] = round(base_amount * next_rung["multiplier"], 2)
            rungs_html = render_rung(ticker, tier, preview, False, extra_cls="pending", price=price, note=note)
        elif fired:
            last_fired = fired[-1]
            rungs_html = render_rung(ticker, tier, last_fired, True, note=note_for(last_fired["id"]))
        else:
            rungs_html = ""
    else:
        # A rung gets a checkbox only while the current price is AT OR BELOW
        # it -- that is the only time the buy is actually available. Once
        # price recovers past a level there is nothing to act on, so the box
        # goes away and the rung drops back to a pending preview. If price
        # falls to it again later in the same period the box returns, and
        # because its id is pinned to the period's first_hit_date, a tick
        # made the first time is still attached: the row comes back already
        # confirmed instead of inviting a second buy.
        #
        # This is why fired_this_period is kept even for rungs price has
        # left behind -- it is the period's memory, not a display list.
        default_hit_date = live_trade_date(s)
        plan_rows = []
        for rung in rungs_to_show(s, base_amount):
            note = note_for(rung["id"])
            if price is not None and price <= rung["level"]:
                entry = dict(rung)
                if not entry.get("first_hit_date"):
                    entry["first_hit_date"] = default_hit_date
                plan_rows.append(render_rung(ticker, tier, entry, True, note=note))
            else:
                plan_rows.append(render_rung(ticker, tier, rung, False, extra_cls="pending", price=price, note=note))
        rungs_html = "".join(plan_rows)

    fired_custom_ids = {f["id"] for f in (s.get("fired_custom") or [])}
    custom_html = ""
    if custom_rungs:
        rows = []
        for r in custom_rungs:
            is_fired = r["id"] in fired_custom_ids
            rows.append(render_rung(ticker, tier, r, is_fired, extra_cls="custom", price=price))
        custom_html = f'<div class="card-sub-title">Your targets (always-on, no period reset)</div><div class="rungs">{"".join(rows)}</div>'

    # Sell targets: same availability rule as a buy rung, mirrored. A sell is
    # actionable once price has risen TO OR ABOVE the level; below it there is
    # nothing to do, so the row is a pending preview showing how far it has to
    # climb.
    sell_rungs = s.get("sell_rungs_today") or []
    fired_sell_by_id = {f["id"]: f for f in (s.get("fired_sell") or [])}
    sell_html = ""
    if sell_rungs:
        rows = []
        for rung in sell_rungs:
            entry = dict(rung)
            memory = fired_sell_by_id.get(rung["id"])
            if memory and memory.get("first_hit_date"):
                entry["first_hit_date"] = memory["first_hit_date"]
            if price is not None and price >= rung["level"]:
                if not entry.get("first_hit_date"):
                    entry["first_hit_date"] = live_trade_date(s)
                rows.append(render_rung(ticker, tier, entry, True, extra_cls="sell", note=note_for(rung["id"])))
            else:
                rows.append(render_rung(ticker, tier, entry, False, extra_cls="sell pending",
                                        price=price, note=note_for(rung["id"])))
        sell_html = ('<div class="card-sub-title">Sell targets (always-on, no period reset)</div>'
                     f'<div class="rungs">{"".join(rows)}</div>')

    # Only surface "Next" separately when it's a below-the-ladder cascade
    # projection not already shown as a pending rung above (avoids showing
    # the same level twice). Single-trigger tiers already show that
    # projection as their one rung, so they never need this line.
    next_html = ""
    if not s.get("buy_enabled", True):
        pass
    elif is_single_trigger:
        pass
    elif next_rung and price and next_rung["id"] not in ladder_ids:
        dist = (next_rung["level"] - price) / price * 100 if price else None
        dist_txt = f" ({dist:+.1f}% away)" if dist is not None else ""
        next_html = f'<div class="next-hint">Next: {next_rung["source"]} at {fmt_price(next_rung["level"])} ×{next_rung["multiplier"]}{dist_txt}</div>'
    elif not next_rung and ladder:
        next_html = '<div class="next-hint">All rungs for this period have fired.</div>'

    mas = s.get("mas") or {}
    ma_strip = "".join(
        f'<span>MA{p}: <b>{fmt_price(mas.get(str(p)))}</b></span>' for p in [60, 100, 150, 200, 250] if mas.get(str(p)) is not None
    )

    period = s.get("period", {})
    period_txt = f'{period.get("type","-")} · resets after {period.get("start_date","-")}'

    err_html = f'<div class="err">{s.get("error")}</div>' if s.get("error") else ""

    if s.get("is_live"):
        time_label = format_et_label(s.get("intraday_price_at"))
        price_sub = (
            f'<div class="price-date"><span class="live-tag">live</span>{time_label}</div>'
            f'<div class="price-date" style="opacity:.65">close {fmt_price(s.get("price"))} &middot; {s.get("price_date","-")}</div>'
        )
    else:
        price_sub = f'<div class="price-date">{s.get("price_date","-")}</div>'

    return f"""<div class="card {'has-open' if has_open else ''}" data-ticker="{ticker}" data-tier="{tier}" data-close="{s.get('price') if s.get('price') is not None else ''}" data-price="{price if price is not None else ''}" data-close-date="{s.get('price_date','-')}">
  <div class="card-head">
    <div><div class="name">{ticker} <span class="sub">{s.get('name','')}</span></div><div class="sub">{tier} &middot; {period_txt}</div></div>
    <div class="price-box" style="text-align:right;"><div class="price">{fmt_price(price)}</div><div class="price-sub">{price_sub}</div></div>
  </div>
  <div class="pills">{''.join(pills)}</div>
  {valuation_line}
  <div class="ma-strip">{ma_strip}</div>
  {guard_html}
  <div class="rungs">{rungs_html if rungs_html else '<div class="next-hint">No ladder available (missing MA data).</div>'}</div>
  {next_html}
  {sell_html}
  {custom_html}
  {err_html}
</div>"""


def pct_diff(price: float | None, ref: float | None) -> float | None:
    """Upside (positive) or downside (negative) from the current price to
    a reference (target/fair value), e.g. price 360 vs fair value 650 is
    +80.6% -- 80.6% upside if it reaches fair value."""
    if price is None or ref is None or price == 0:
        return None
    return round((ref - price) / price * 100, 2)


def collect_valuation_rows(stocks_cfg: dict, stocks_state: dict, tiers: set) -> list[dict]:
    """Build valuation rows straight from config, independent of whether
    run_check.py has ever produced a state.json entry for that ticker yet
    (a freshly-added stock has no price until the next real price fetch --
    still worth showing target/fair value for, with the % columns pending)."""
    rows = []
    for ticker, cfg in stocks_cfg.items():
        if cfg.get("tier") not in tiers or cfg.get("is_etf"):
            continue
        if cfg.get("target_price") is None and cfg.get("fair_value") is None:
            continue
        s = stocks_state.get(ticker) or {}
        price = s.get("display_price", s.get("price"))
        rows.append(
            {
                "ticker": ticker,
                "name": cfg.get("name", ticker),
                "tier": cfg.get("tier"),
                "price": price,
                "target_price": cfg.get("target_price"),
                "fair_value": cfg.get("fair_value"),
                "vs_target_pct": pct_diff(price, cfg.get("target_price")),
                "vs_fair_value_pct": pct_diff(price, cfg.get("fair_value")),
            }
        )
    return rows


def render_val_row(s: dict, max_abs: float) -> str:
    ticker = s["ticker"]
    pct = s["vs_fair_value_pct"]
    if pct is None:
        return f"""<div class="val-row">
  <div class="val-label"><b>{ticker}</b><span>{s.get('tier','')} &middot; fair {fmt_price(s.get('fair_value'))}</span></div>
  <div class="val-track"><div class="zero"></div></div>
  <div class="val-pct" style="color:var(--text-muted)">pending</div>
</div>"""
    cls = "good" if pct > 0 else "bad"
    half_pct = min(abs(pct) / max_abs * 50, 50) if max_abs else 0
    if pct > 0:
        style = f"right:50%; width:{half_pct:.2f}%;"
    else:
        style = f"left:50%; width:{half_pct:.2f}%;"
    return f"""<div class="val-row">
  <div class="val-label"><b>{ticker}</b><span>{s.get('tier','')} &middot; fair {fmt_price(s.get('fair_value'))}</span></div>
  <div class="val-track"><div class="zero"></div><div class="val-bar {cls}" style="{style}"></div></div>
  <div class="val-pct {cls}">{pct:+.1f}%</div>
</div>"""


def render_val_table_row(s: dict) -> str:
    tp, fp = s["vs_target_pct"], s["vs_fair_value_pct"]
    tp_txt = f'<td class="{"good" if tp > 0 else "bad"}">{tp:+.1f}%</td>' if tp is not None else '<td style="color:var(--text-muted)">pending</td>'
    fp_txt = f'<td class="{"good" if fp > 0 else "bad"}">{fp:+.1f}%</td>' if fp is not None else '<td style="color:var(--text-muted)">pending</td>'
    return (
        f"<tr><td>{s['ticker']} <span style='color:var(--text-muted)'>{s.get('name','')}</span></td>"
        f"<td>{s.get('tier','')}</td>"
        f"<td>{fmt_price(s.get('display_price', s.get('price')))}</td>"
        f"<td>{fmt_price(s.get('target_price'))}</td>"
        f"{tp_txt}"
        f"<td>{fmt_price(s.get('fair_value'))}</td>"
        f"{fp_txt}</tr>"
    )


def render_valuation_section(title: str, note: str, rows: list[dict]) -> str:
    if not rows:
        return ""
    rows = sorted(rows, key=lambda s: (s["vs_fair_value_pct"] is None, -(s["vs_fair_value_pct"] or 0)))
    available = [s["vs_fair_value_pct"] for s in rows if s["vs_fair_value_pct"] is not None]
    max_abs = max((abs(v) for v in available), default=1.0) or 1.0

    chart_rows = "".join(render_val_row(s, max_abs) for s in rows)
    table_rows = "".join(render_val_table_row(s) for s in rows)

    return f"""
<div class="section-title">{title}</div>
<div class="val-caption">{note}</div>
<div class="val-chart">
  {chart_rows}
  <div class="val-legend"><span><span class="sw" style="background:var(--good)"></span>undervalued vs fair value</span><span><span class="sw" style="background:var(--bad)"></span>overvalued vs fair value</span></div>
</div>
<table class="val-table">
  <thead><tr><th>Stock</th><th>Tier</th><th>Price</th><th>Target</th><th>vs Target</th><th>Fair Value</th><th>vs Fair Value</th></tr></thead>
  <tbody>{table_rows}</tbody>
</table>
"""


def render_valuation_tab(stocks_state: dict, stocks_cfg: dict, rules: dict) -> str:
    fund_dates = {stocks_cfg[t].get("fundamentals_updated") for t in stocks_cfg if stocks_cfg[t].get("fundamentals_updated")}
    sources = {stocks_cfg[t].get("fundamentals_source") for t in stocks_cfg if stocks_cfg[t].get("fundamentals_source")}
    fund_date = max(fund_dates) if fund_dates else "not yet set"
    source_txt = ", ".join(sorted(s for s in sources if s)) or "not yet set"
    common_note = f"Sorted most-undervalued (green, left) to most-overvalued (red, right) vs each stock's fair value estimate. Source: <b>{source_txt}</b>, last updated <b>{fund_date}</b>. \"pending\" means no price fetched for that stock yet -- fills in on the next daily refresh."

    main_rows = collect_valuation_rows(stocks_cfg, stocks_state, {"T1", "T2", "T3", "T3.5"})
    t5t9_rows = collect_valuation_rows(stocks_cfg, stocks_state, {"T5", "T9"})

    sections = [
        render_valuation_section(
            "T1 – T3.5 (full ladder tiers)",
            common_note + " Use this to sanity-check whether a stock's tier assignment / MA ladder still matches how cheap or expensive it actually looks.",
            main_rows,
        ),
        render_valuation_section(
            "T5 &amp; T9 (single MA250-trigger tiers)",
            common_note + " Same chart/table as above, broken out separately since these tiers use just one trigger (MA250) instead of the full 3-rung ladder.",
            t5t9_rows,
        ),
    ]
    body = "".join(s for s in sections if s)
    return body or '<div class="empty-log">No fair value / target price data yet. Add it to config/stocks.yaml.</div>'


def warn_orphan_notes(rung_notes: dict, stocks_state: dict) -> list[str]:
    """Report note keys in config/rung_notes.yaml that match no current rung.

    Rung ids are derived from the MAs, so they move: a merge or split of a
    support cluster (MA100 drifting within cluster_merge_pct of MA200 and
    back) renames the rung, and a note keyed on the old id then renders
    nowhere -- silently, which is how a note can look lost. Ordering flips
    are handled by normalize_rung_id; anything left over is printed here so
    the key can be re-pointed by hand.
    """
    orphans = []
    for ticker, notes in (rung_notes or {}).items():
        s = stocks_state.get(ticker)
        if not s:
            orphans.append(f"{ticker}: ticker not in state.json")
            continue
        known = {
            normalize_rung_id(r["id"])
            for group in ("ladder", "full_ladder_today", "fired_this_period", "custom_rungs_today")
            for r in (s.get(group) or [])
        }
        for key in notes or {}:
            if normalize_rung_id(key) not in known:
                orphans.append(f"{ticker}|{key}")
    for orphan in orphans:
        print(f"[rung_notes] note key matches no rung today: {orphan}", file=sys.stderr)
    return orphans


def build() -> str:
    rules = load_rules()
    state = load_state()
    stocks_cfg = {s["ticker"]: s for s in load_stocks()}
    stocks_state = state.get("stocks", {})
    rung_notes = load_rung_notes()
    warn_orphan_notes(rung_notes, stocks_state)

    # Recompute target/fair-value figures from the current config against the
    # last known price, rather than trusting whatever run_check.py baked into
    # state.json -- this way editing config/stocks.yaml (e.g. after you paste
    # fresh moomoo numbers) shows up on rebuild even without a fresh network
    # fetch of prices.
    for ticker, s in stocks_state.items():
        cfg = stocks_cfg.get(ticker, {})
        s["ticker"] = ticker
        live_price = s.get("intraday_price")
        s["is_live"] = live_price is not None
        s["display_price"] = live_price if live_price is not None else s.get("price")
        if cfg.get("is_etf"):
            continue
        price = s["display_price"]
        s["target_price"] = cfg.get("target_price")
        s["fair_value"] = cfg.get("fair_value")
        s["vs_target_pct"] = pct_diff(price, cfg.get("target_price"))
        s["vs_fair_value_pct"] = pct_diff(price, cfg.get("fair_value"))

    open_count = sum(len(s.get("fired_this_period", []) or []) for s in stocks_state.values())
    stale_count = sum(1 for s in stocks_state.values() if s.get("data_stale"))
    price_dates = [s.get("price_date") for s in stocks_state.values() if s.get("price_date")]
    price_date = max(price_dates) if price_dates else "-"
    live_times = [s.get("intraday_price_at") for s in stocks_state.values() if s.get("intraday_price_at")]
    live_snapshot_html = (
        f' &middot; live snapshot <b>{format_et_label(max(live_times))}</b>' if live_times else ""
    )
    fund_dates = [
        stocks_cfg[t].get("fundamentals_updated") for t in stocks_cfg if stocks_cfg[t].get("fundamentals_updated")
    ]
    fund_date = max(fund_dates) if fund_dates else "not yet run"

    stale_banner = ""
    if stale_count:
        stale_banner = f'<div class="stale-banner">{stale_count} stock(s) have stale or missing price data — check the card for details.</div>'

    sections = []
    for tier in TIER_ORDER:
        tickers = [t for t, s in stocks_cfg.items() if s.get("tier") == tier]
        if not tickers:
            continue
        tier_cfg = rules["tiers"].get(tier, {})
        meta = f'base {fmt_money(tier_cfg.get("base_amount"), rules.get("currency","SGD"))} &middot; refresh {tier_cfg.get("refresh","-")} &middot; MA{"/".join(str(m) for m in tier_cfg.get("ma_ladder",[]))}'
        cards = []
        for ticker in sorted(tickers):
            s = stocks_state.get(ticker, {"tier": tier, "error": "no data yet"})
            cards.append(render_card(ticker, s, rules, rung_notes))
        sections.append(
            f'<div class="tier-section"><div class="tier-head"><h2>{tier}</h2><span class="meta">{meta}</span></div>'
            f'<div class="cards">{"".join(cards)}</div></div>'
        )

    valuation_html = render_valuation_tab(stocks_state, stocks_cfg, rules)

    html = TEMPLATE
    html = html.replace("__TITLE__", "DCA Alert Dashboard")
    html = html.replace("__PRICE_DATE__", str(price_date))
    html = html.replace("__LIVE_SNAPSHOT__", live_snapshot_html)
    html = html.replace("__GENERATED_AT__", state.get("generated_at") or "-")
    html = html.replace("__FUND_DATE__", str(fund_date))
    html = html.replace("__STALE_BANNER__", stale_banner)
    html = html.replace("__OPEN_COUNT__", str(open_count))
    html = html.replace("__STOCK_COUNT__", str(len(stocks_cfg)))
    html = html.replace("__CURRENCY__", rules.get("currency", "SGD"))
    html = html.replace("__STALE_COUNT__", str(stale_count))
    html = html.replace("__TIER_SECTIONS__", "".join(sections))
    html = html.replace("__ORDER_SHEET__", render_order_sheet(stocks_state, stocks_cfg, rules))
    LAST_PLANS.clear()
    LAST_PLANS.update(export_plans(stocks_state, stocks_cfg, rules))
    html = html.replace("__ORDER_AMEND_PCT__", str(float(rules.get("order_amend_pct", 2.0))))
    html = html.replace("__VALUATION_TAB__", valuation_html)
    html = html.replace("__STATE_JSON__", json.dumps(state).replace("</", "<\\/"))
    return html


def main():
    html = build()
    out_dir = ROOT / "dashboard"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "index.html"
    out_path.write_text(html)
    print(f"Wrote {out_path}")
    plans_path = out_dir / "plans.json"
    plans_path.write_text(json.dumps(LAST_PLANS, indent=1, sort_keys=True) + "\n")
    print(f"Wrote {plans_path}")


if __name__ == "__main__":
    main()
