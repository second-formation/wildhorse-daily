"""The user guide: how to read the daily page and turn a call into an order."""
from . import clock12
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
<li>The page checks the date for you. On the trading day it shows the plays with no box above them. On any other day a box at the top says the plays are a preview for a named day, or that the page was not rebuilt.</li>
<li>If a box headed "Check the data before trading" is on the page, read it first. It means the prices are behind or incomplete.</li>
<li>"Today in order" lists the day's steps by the time you act on them, each with the side and the lots once they are known. The first step is to check that the balance matches TX3. The cards below follow the same order with the time in large type.</li>
<li>On your first visit, set your balance under "Your account", then open "Change risk and contract sizes" and set your risk a trade and the dollars a point for 1 lot of each index. The last number is in the contract details on your platform. The browser remembers them, so each phone or computer needs this once</li>
</ol></section>

<section><h2>2. Placing each trade</h2>
<p>There is one card for each index. The card names a play, and its order ticket turns the play into an order.</p>
<table><thead><tr><th>Play on the card</th><th>When</th><th>What you type</th></tr></thead><tbody>
<tr><th scope="row">Buy the open, Sell the open</th><td>09:30</td><td>Nothing. The side and the lots are already shown.</td></tr>
<tr><th scope="row">Sell at noon</th><td>12:00</td><td>Nothing. The side and the lots are already shown. This play is on the page only from the 16th of the month to the third Friday, in all three indexes.</td></tr>
<tr><th scope="row">Noon buy</th><td>12:00</td><td>Nothing. On days 1 to 15 of the month a section under the cards has all three indexes, sized at half your risk a trade, or less when the daily cap needs it. Where your morning trade in an index is a sale, the ticket asks whether it is still open and shows SKIP if it is. Buy each index at 12:00 unless your trade in it today is a sale that is still open. Each index has its own order ticket there, with the side and the lots already shown, and its own 12:00 row in "Today in order". Tick the row to record the buy in your ledger. If you did not take it, choose "I did not take this trade". The line "Daily cap today" under Your account shows what each trade and each noon buy risks today.</td></tr>
<tr><th scope="row">Month end trade: sell the open, or buy the open</th><td>09:30</td><td>Nothing. The side and the lots are already shown. This play can be on the page on the last three sessions of the month, in all three indexes, when stocks and bonds are 3 points or more apart over the month. The card shows the figures behind it.</td></tr>
<tr><th scope="row">December gap day buy: buy the open</th><td>09:30</td><td>Nothing. The side and the lots are already shown. This play is on the page in December only, in all three indexes, on the full sessions after the third Friday that come before the last three sessions of the month.</td></tr>
<tr><th scope="row">No trade</th><td>None</td><td>Nothing. After the third Friday of the month the plan does not trade, and each card says so. The exceptions are the month end trade and, in December, the December gap day buy. A card also says No trade when the table has no play for the day.</td></tr>
<tr><th scope="row">Follow or Fade the first half hour</th><td>10:00</td><td>The 09:30 price and the 10:00 price.</td></tr>
<tr><th scope="row">Follow or Fade the gap</th><td>09:30</td><td>The 09:30 price.</td></tr>
<tr><th scope="row">Fade the first stretch</th><td>The first stretch from 09:45 to 15:00</td><td>Tap Buy or Sell when the stretch comes. The ticket says what to draw on the chart.</td></tr>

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
<li>Close the trade at 4:00pm New York if the stop has not been hit. Nothing is held overnight.</li>
<li>One trade in each index a day, at most.</li>
<li>If the two prices are equal, the ticket says "No move, so no trade". If no stretch comes by 15:00, there is no trade.</li>
<li>The rule trades full sessions only. The page knows the exchange holidays and the short sessions through 2028. On those days it says so, shows the plays of the next full session as a preview, and locks the steps.</li>
<li>A preview is rebuilt on the morning of its session, and its plays can change. The plays shown before a short session are usually replaced after it, because the state then comes from the short session.</li>
<li>The next morning the page scores yesterday's calls under "The page's own record".</li>
</ul></section>

<section id="ledger"><h2>4. Recording your trades: the ledger</h2>
<p>Every trade you take goes into your private ledger. <a href="ledger.html">Open my ledger</a> to see your balance, your progress against the prop firm rules, and every day and every trade. Anyone with the link sees the ledger page and the results card in percent of the starting balance and in R only. Dollar amounts, sizes and notes show only on a device that has your ledger key. Saving or changing trades needs the key too.</p>
<h3>Once on each phone or computer</h3>
<ol>
<li>On the daily page, open "Trade ledger" under "Your account".</li>
<li>Paste your ledger key and tap Connect. The page should say "Ledger read at" and a time. The device remembers the key.</li>
<li>On a connected device, "Your account" is linked to the ledger. The balance is your ledger balance. When you change the balance, the risk a trade or the dollars a point, the page asks before it saves the change to the ledger; once saved, every device with the key uses it. Without the key, the numbers are kept on that device only</li>
<li>Set the starting balance, the account size the prop firm rules are measured from, under "Edit the ledger" on <a href="ledger.html#edit">the ledger page</a>. The 10% target and the loss limits are measured from it.</li>
</ol>
<h3>Each trade</h3>
<ol>
<li>Place the trade, then tick its time in "Today in order".</li>
<li>A box asks for the side, the lots, your fill price and the stop. They are filled in from the order ticket. Correct them to match your platform and tap "Save and mark done". The step is marked done only once the trade is saved.</li>
<li>If you did not take the trade, tap "I did not take this trade. Mark it done". Nothing is saved for it, and the step stays ticked.</li>
<li>A tick is your own mark that the step is dealt with. A step whose ticket says SKIP or No trade is ticked with one tap and saves nothing. The ledger never clears a tick. The marks are kept in their own file in your private ledger, apart from the trades, so every device with the key shows the same ticks.</li>
<li>Under the list, a line counts the steps done. It reads "Every step for today is done" when none is left.</li>
<li>A step can be ticked on its own trading day only, by the New York date. On any other day the tickets are a preview and the boxes are locked.</li>
<li>Unticking a trade that is in the ledger first asks "Remove this trade from the ledger?". Unticking deletes the row of a trade that is not scored yet. A scored trade stays in the ledger, and you delete it on the ledger page. Unticking a step that was only a mark removes the mark and nothing else.</li>
<li>On a device without the key, a tick first asks "Mark this step done?", and the tick is kept on that device only.</li>
</ol>
<h3>Closing out the day</h3>
<ol>
<li>After the close, tick the close in "Today in order".</li>
<li>On a device with the key, the next step is "Personal account: close the mirrored positions". It is a reminder only and saves nothing to the ledger. The screenshot reader opens once both are ticked.</li>
<li>The screenshot step is ticked when a screenshot is saved. With nothing to upload, tap "No screenshot to upload. Mark it done" in the reader.</li>
<li>In the evening the page moves to the next session. A block above the list then shows the day just closed: the steps still open, which you can tick there, or "every step is done".</li>
<li>For each trade, choose how it closed: at 16:00, stopped out, or by hand. Type the exit price your platform shows. Choosing "Stopped out" fills in the stop price for you.</li>
<li>The dollars are worked out from the exit. Type over them to match your broker after commission. Tap "Save and mark done".</li>
<li>If you leave an exit blank, the page scores that trade from its own prices after the close.</li>
</ol>
<h3>Seeing your results</h3>
<ul>
<li>"My results" at the top of the daily page shows your profit, the progress bar to the target and the last session's trades. With the key it shows your balance and dollars. Without it, percent and R.</li>
<li>"The rule and you" on the ledger page sets your scored trades beside the calls the page published for the same days. It splits the difference into calls you did not take, trades on the opposite side, your fills against the rule's prices, and the rest. It also shows the risk you took on an average trade.</li>
<li>Results are published after the close, in the evening, and again before the open.</li>
<li>When a trade wins, fireworks burst across the screen the next time you open the daily page, and a box shows the result. Each win is shown once on each device.</li>
</ul>
<h3>Editing the ledger</h3>
<ol>
<li><a href="ledger.html#edit">Open my ledger</a> and tap "Edit the ledger" at the bottom. Paste the key if the device asks for it.</li>
<li>Change any number: side, lots, entry, exit, how it closed, stop, dollars after costs, R, or the note. Changing a price or the lots works the dollars and R out again. Type over them to set them yourself.</li>
<li>Change the starting balance at the top of the section. Progress to the target and the loss limits is measured from it.</li>
<li>Tap "Add a trade" for a trade you did not tick. Tap "Delete this trade" twice to remove one.</li>
<li>Tap Save. A trade you edit is never rescored by the page. On a device with the ledger key the balance, the last session and the tables update at once. The balance chart and "The rule and you" update at the next run.</li>
</ol>
<h3>Closing out the day from a screenshot</h3>
<ol>
<li>After 16:00, take a screenshot of the Closed tab in Match-Trader with every trade of the day and the Total Profit line showing.</li>
<li>On <a href="ledger.html">the ledger page</a>, under "Read your closed trades from a screenshot", choose the picture. It is read on the device and not sent anywhere.</li>
<li>Check the result. Each trade is matched to your ledger and checked against your fill price, and the trades must add up to TX3's Total Profit. Lines marked in red need a look: a trade in the ledger but not in the screenshot, a fill that does not agree with TX3's profit, or a line that could not be read.</li>
<li>Tap Save. TX3's lots, close price and profit go into the ledger, and the balance updates at once.</li>
</ol>
</section>

<section><h2>5. What else is on the page</h2>
<ul>
<li>The horse at the top shows a mood: Head down, Wary, Steady, Trotting or Charging. It is set by the total result of the rule over the last five sessions and by nothing else. It looks back. It is not a forecast. In the history, the day after the best mood was weaker than the day after the worst.</li>
<li>"The page's own record" lists the calls the page published before their session, with each result. A chart of the running total joins it once 20 calls are scored. Your own trades are in <a href="ledger.html">your ledger</a>.</li>
<li>"Backtest: the past 12 months" is folded away below it. Tap the line to open the chart. It is a backtest, not the record of the page's calls.</li>
<li>"Tables changed this month" is a folded line under the cards. It lists the plays that the refit on the first of the month replaced, by index and by yesterday's state.</li>
<li>The <a href="strategy.html">strategy page</a> explains the rule and shows every year from 2015.</li>
<li>"<a href="eval.html">Prop firm test</a>" shows how the rule would have done on an evaluation with a 10% target, a 10% overall drawdown and a 5% daily drawdown, started on every trading day in the history.</li>
<li>"Ask a question" opens a page where you type a question about anything here and Claude answers from the notes of these pages. It needs a Claude account. It cannot see the live numbers, so type what a card shows if you ask about it.</li>
</ul></section>

<section><h2>6. If something looks wrong</h2>
<ul>
<li>A box says "These plays were for" an earlier day: the morning job did not run. Do not trade from those numbers. The owner of the page starts the job on GitHub: open the Actions tab, pick "Wild Horse daily" in the left sidebar, and use the Run workflow button. The page loads the new build by itself, in about two minutes.</li>
<li>A line says a newer page is ready: tap "Load it". The page loads a newer build by itself, except while prices are typed into a ticket, and except on the trading day when the newer page is for the next session.</li>
<li>The size looks off: check the dollars a point for 1 lot against the contract details on your platform.</li>
<li>The page places no trades, has no live prices and sends no alerts. All times are New York.</li>
</ul></section>

<footer>This guide explains how to use a page that reports a rule. It is not investment advice. Whether to trade it is your decision.</footer>
</main></body></html>
"""


def write_guide(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "w").write(clock12.html(PAGE))
