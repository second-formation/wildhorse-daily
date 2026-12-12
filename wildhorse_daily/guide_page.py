"""The user guide: how to read the daily page and turn a call into an order."""
import os

PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex, nofollow">
<title>Wild Horse: how to use the daily page</title>
<style>
:root { color-scheme: light dark; --bg:#f6f5f1; --card:#ffffff; --ink:#1c1b19; --soft:#6b675f; --line:#e3e0d8; --accent:#8a4b12; }
@media (prefers-color-scheme: dark) { :root { --bg:#16150f; --card:#201f18; --ink:#f1eee6; --soft:#a8a397; --line:#35332a; --accent:#cc8d49; } }
* { box-sizing: border-box; } body { margin:0; background:var(--bg); color:var(--ink); font:16px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif; }
main { max-width: 760px; margin: 0 auto; padding: 26px 18px 56px; }
a { color: var(--accent); }
header h1 { font-size: 1.6rem; margin: 0 0 4px; } header p { margin: 0; color: var(--soft); }
.nav { display:grid; grid-template-columns:1fr 1fr; gap:10px; margin-top:14px; max-width:560px; } .nav a { display:flex; align-items:center; justify-content:center; min-height:48px; padding:10px 14px; border-radius:12px; background:var(--accent); color:var(--bg); font-weight:700; text-decoration:none; text-align:center; line-height:1.25; } .nav a:hover, .nav a:focus-visible { filter:brightness(1.12); outline:2px solid var(--ink); outline-offset:2px; }
section { background: var(--card); border: 1px solid var(--line); border-radius: 14px; padding: 16px 18px 12px; margin-top: 16px; }
h2 { font-size: 1.05rem; margin: 0 0 8px; } h3 { font-size: .95rem; margin: 14px 0 4px; }
ol, ul { margin: 0 0 6px; padding-left: 22px; } li { margin-bottom: 6px; }
table { width: 100%; border-collapse: collapse; font-size: .92rem; margin: 4px 0 10px; }
th, td { text-align: left; vertical-align: top; padding: 6px 10px 6px 0; border-bottom: 1px solid var(--line); }
thead th { color: var(--soft); font-weight: 600; } tr:last-child th, tr:last-child td { border-bottom: 0; }
.example { border-left: 3px solid var(--accent); padding: 2px 0 2px 12px; margin: 8px 0 6px; color: var(--soft); }
footer { margin-top: 22px; color: var(--soft); font-size: .85rem; }
@media print { .nav { display: none; } body { background: #fff; font-size: 12px; } main { padding: 0; max-width: none; } section { break-inside: avoid; } }
</style></head><body><main>
<header><h1>Wild Horse: how to use the daily page</h1>
<nav class="nav" aria-label="More pages"><a href="./">Today's plays</a><a href="strategy.html">The strategy</a><a href="eval.html">Prop firm test</a><a href="ledger.html">My ledger</a><a href="https://claude.ai/artifact/WdCEpzbXbECf4QncVdkD1T" target="_blank" rel="noopener">Ask a question</a></nav></header>

<section><h2>1. Each trading morning</h2>
<ol>
<li>Open the <a href="./">daily page</a> before 09:30 New York. It is rebuilt every weekday morning from fresh prices.</li>
<li>Check that the heading shows today's date and that the "Updated" line is from this morning.</li>
<li>If a box headed "Check the data before trading" is on the page, read it first. It means the prices are behind or yesterday was a short session.</li>
<li>"Today in order" lists the day's trades by the time you act on them, and the cards below follow the same order with the time in large type.</li>
<li>On your first visit, tap the numbers under "Your account" and set your balance, your risk a trade, and the dollars a point for 1 lot of each index. The last number is in the contract details on your platform. The browser remembers them, so each phone or computer needs this once.</li>
</ol></section>

<section><h2>2. Placing each trade</h2>
<p>There is one card for each index. The card names a play, and its order ticket turns the play into an order.</p>
<table><thead><tr><th>Play on the card</th><th>When</th><th>What you type</th></tr></thead><tbody>
<tr><th scope="row">Buy the open, Sell the open</th><td>09:30</td><td>Nothing. The side and the lots are already shown.</td></tr>
<tr><th scope="row">Follow or Fade the first half hour</th><td>10:00</td><td>The 09:30 price and the 10:00 price.</td></tr>
<tr><th scope="row">Follow or Fade the gap</th><td>09:30</td><td>The 09:30 price.</td></tr>
<tr><th scope="row">Fade the first stretch</th><td>The first stretch from 09:45 to 15:00</td><td>Tap Buy or Sell when the stretch comes. The ticket says what to draw on the chart.</td></tr>
<tr><th scope="row">No trade</th><td></td><td>Nothing to do in that index today.</td></tr>
</tbody></table>
<ol>
<li>Read the bold line on the ticket. It gives the side and the size in lots.</li>
<li>Place a market order for that side and size.</li>
<li>Type your fill price into the ticket. It shows the exact stop loss price. Set that stop on your platform.</li>
<li>"Copy the ticket" puts the whole order on one line, for your notes.</li>
</ol>
<p class="example">Example. The card says "Follow the first half hour". At 10:00 you type 7,050 and 7,062.6. The ticket answers "BUY 6.97 lots, stop loss 6,919.3".</p>
</section>

<section><h2>3. During and after the session</h2>
<ul>
<li>Leave the stop where it is.</li>
<li>Close the trade at 16:00 New York if the stop has not been hit. Nothing is held overnight.</li>
<li>One trade in each index a day, at most.</li>
<li>If the two prices are equal, the ticket says "No move, so no trade". If no stretch comes by 15:00, there is no trade.</li>
<li>Do not trade on a market holiday or a short session. The page does not know them.</li>
<li>The next morning the page scores yesterday's calls under "Recent calls".</li>
</ul></section>

<section id="ledger"><h2>4. Recording your trades: the ledger</h2>
<p>Every trade you take goes into your private ledger. <a href="ledger.html">Open my ledger</a> to see your balance, your progress against the prop firm rules, and every day and every trade. Anyone with the link can view the ledger page and the results card on the daily page. Saving or changing trades needs your ledger key.</p>
<h3>Once on each phone or computer</h3>
<ol>
<li>On the daily page, open "Trade ledger" under "Your account".</li>
<li>Paste your ledger key and tap Connect. The page should say "Ledger read at" and a time. The device remembers the key.</li>
<li>"Your account" is linked to the ledger. The balance is your ledger balance. On a connected device, a change to the risk a trade or the dollars a point is saved to the ledger and used on every device. Typing the balance from your platform sets the ledger to that balance: the difference is kept as "results before this ledger", and the starting balance stays as it is.</li>
<li>Set the starting balance, the account size the prop firm rules are measured from, under "Edit the ledger" on <a href="ledger.html#edit">the ledger page</a>. The 10% target and the loss limits are measured from it.</li>
</ol>
<h3>Each trade</h3>
<ol>
<li>Place the trade, then tick its time in "Today in order".</li>
<li>A box asks for the side, the lots, your fill price and the stop. They are filled in from the order ticket. Correct them to match your platform and tap "Save and mark done". The step is marked done only once the trade is saved.</li>
<li>If you did not take the trade, tap "I did not take this trade. Mark it done". Nothing is saved for it.</li>
</ol>
<h3>Closing out the day</h3>
<ol>
<li>After the 16:00 close, tick 16:00 in "Today in order".</li>
<li>For each trade, choose how it closed: at 16:00, stopped out, or by hand. Type the exit price your platform shows. Choosing "Stopped out" fills in the stop price for you.</li>
<li>The dollars are worked out from the exit. Type over them to match your broker after commission. Tap "Save and mark done".</li>
<li>If you leave an exit blank, the page scores that trade from its own prices after the close.</li>
</ol>
<h3>Seeing your results</h3>
<ul>
<li>"My results" at the top of the daily page shows your balance, your profit, the progress bar to the target and the last session's trades.</li>
<li>Results are published after the close, in the evening, and again before the open.</li>
<li>When a trade wins, fireworks burst across the screen the next time you open the daily page, and a box shows the result. Each win is shown once on each device.</li>
</ul>
<h3>Editing the ledger</h3>
<ol>
<li><a href="ledger.html#edit">Open my ledger</a> and tap "Edit the ledger" at the bottom. Paste the key if the device asks for it.</li>
<li>Change any number: side, lots, entry, exit, how it closed, stop, dollars after costs, R, or the note. Changing a price or the lots works the dollars and R out again. Type over them to set them yourself.</li>
<li>Change the starting balance at the top of the section. Progress to the target and the loss limits is measured from it.</li>
<li>Tap "Add a trade" for a trade you did not tick. Tap "Delete this trade" twice to remove one.</li>
<li>Tap Save. A trade you edit is never rescored by the page. The results update at the next run, or within about two minutes if your ledger key also has Actions read and write on wildhorse-daily.</li>
</ol>
</section>

<section><h2>5. What else is on the page</h2>
<ul>
<li>The horse at the top shows a mood: Head down, Wary, Steady, Trotting or Charging. It is set by the total result of the rule over the last five sessions and by nothing else. It looks back. It is not a forecast. In the history, the day after the best mood was weaker than the day after the worst.</li>
<li>The chart is a backtest of the rule over its last 250 sessions.</li>
<li>"Recent calls" is the record of the calls the page has published, with each result. Your own trades are in <a href="ledger.html">your ledger</a>.</li>
<li>The <a href="strategy.html">strategy page</a> explains the rule and shows every year from 2015.</li>
<li>"<a href="eval.html">Prop firm test</a>" shows how the rule would have done on an evaluation with a 10% target, a 10% overall drawdown and a 5% daily drawdown, started on every trading day in the history.</li>
<li>"Ask a question" opens a page where you type a question about anything here and Claude answers from the notes of these pages. It needs a Claude account. It cannot see the live numbers, so type what a card shows if you ask about it.</li>
</ul></section>

<section><h2>6. If something looks wrong</h2>
<ul>
<li>The "Updated" line is old: the morning job did not run. The owner of the page can start it by hand in the repository on GitHub. Open the Actions tab, pick "Wild Horse daily" in the left sidebar, and use the Run workflow button.</li>
<li>The size looks off: check the dollars a point for 1 lot against the contract details on your platform.</li>
<li>The page places no trades, has no live prices and sends no alerts. All times are New York.</li>
</ul></section>

<footer>This guide explains how to use a page that reports a rule. It is not investment advice. Whether to trade it is your decision.</footer>
</main></body></html>
"""


def write_guide(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "w").write(PAGE)
