"use strict";
// "How to use": one page, linked from Me. Pictures are made of the app's own pieces, with example numbers, so they
// always look like the real thing. They are hidden from screen readers: the text beside them says the same.

const GUIDE_SPLITS = [
  ["equal", "Equal", "Everybody pays the same. Untick whoever was not there.", { mode: "equal", members: [1, 2, 3] }],
  ["exact", "Amount", "Type what you know. Whoever is left empty shares the rest.", { mode: "exact", members: [1, 2, 3], values: { 1: 3000 } }],
  ["percent", "%", "Here 50, 30 and 20. Good for splitting by income.", { mode: "percent", values: { 1: 50, 2: 30, 3: 20 } }],
  ["shares", "Shares", "Rui brought a friend, so he counts as 2.", { mode: "shares", values: { 1: 1, 2: 1, 3: 2 } }],
  ["items", "Items", "Each pays for what they had: 20, 15 and 15. The 10 € tip is spread fairly.",
    { mode: "items", members: [1, 2, 3], items: [{ amount: 2000, members: [1] }, { amount: 1500, members: [2] }, { amount: 1500, members: [3] }] }],
];

async function viewGuide() {
  const other = S.config.users.find((u) => u !== S.user) || "Sam", you = "You";
  const art = (html) => `<div class="g-art" aria-hidden="true">${html}</div>`;
  const row = (icon, name, sub, right = "") => `<div class="space"><span class="emoji">${icon}</span><span class="grow"><b>${esc(name)}</b><span class="dim">${esc(sub)}</span></span>${right}</div>`;
  const part = (id, title, pic, text) => `<section class="g-part" id="g-${id}"><h2>${title}</h2>${pic}${text}</section>`;
  const parts = [
    ["add", "Add", "Add an expense", art(`<div class="g-line g-head"><b>Add expense</b><span class="btn gold">Save</span></div><div class="g-amount">32,50</div><div class="g-line"><span>Farmácia</span><span class="g-pill">💊 Health</span></div>`),
      `<p>Tap <b class="g-plus">+</b>, type the amount and what it was for, then <b>Save</b>. That is all most expenses need.</p>
       <p>The app guesses the category. It also shows who paid and how it is split: tap either one to change it.</p>`],
    ["spaces", "Spaces", "Pick where it goes", art(`<div class="rows">${row("💛", "Us", `For you and ${other}`)}${row("👤", "Personal", "Only you see it")}${row("✈️", "Trips and groups", "With friends, even without the app")}</div>`),
      `<p>Every expense lives in a space. Start a trip with <b>New trip or group</b> on Home, and add friends by name. They don't need the app.</p>`],
    ["split", "Split", "Split it any way", `<div class="g-art"><p class="g-cap">A dinner of ${money(6000)}. Tap to compare:</p>
        <div class="seg" role="radiogroup" aria-label="Ways to split">${GUIDE_SPLITS.map(([id, name]) => `<button role="radio" data-split="${id}">${name}</button>`).join("")}</div>
        <div id="g-result" aria-live="polite"></div></div>`,
      `<p>Tap the word after “split” when you add an expense. If you two always split the same way, set it once and tap <b>Always split like this</b>.</p>`],
    ["settle", "Settle up", "Settle up", art(`<div class="rows"><div class="pay"><span class="grow"><b>${esc(other)} → you</b><span class="dim">${money(4500)}</span></span><span class="btn">Mark paid</span></div></div>`),
      `<p>Open a space and tap <b>Settle up</b> to see the fewest payments that clear everything.</p>
       <p>Pay as usual, with MB WAY or a transfer, then tap <b>Mark paid</b>. The app only keeps the record, it never moves money.</p>`],
    ["spending", "Spending", "See where it goes", art(barRows([{ label: "🛒 Groceries", amount: 18640 }, { label: "🍽️ Restaurants", amount: 9250 }, { label: "🚇 Transport", amount: 4000 }], "EUR")),
      `<p><b>Spending</b> counts only your part: a ${money(6000)} dinner split in two is ${money(3000)} for you. Tap a month or a category to look closer.</p>`],
    ["away", "Abroad", "Abroad or offline", art(`${leader("Dinner in New York", money(5000, "USD"))}${leader("Charged by the bank", money(4620), "total")}`),
      `<p>Pick the currency next to the amount. The app finds the rate of that day, or you can type what the bank charged.</p>
       <p>No signal? Save anyway. The expense waits on your phone and goes out when you are back online.</p>`],
    ["undo", "Mistakes", "Fix a mistake", art(`<div class="g-toast"><span>Saved</span><u>Undo</u></div>`),
      `<p>Tap <b>Undo</b> right after saving, or open the expense and tap <b>Edit</b>. Nothing is lost: each space has a <b>History</b> in its settings, and <a class="inline-link g-in" href="#/me/deleted">deleted expenses</a> can come back.</p>`],
  ];
  view.innerHTML = `<div class="top"><a class="link" href="#/me">‹ Me</a></div><h1>How to use</h1>
    <div class="chips" role="group" aria-label="Jump to">${parts.map(([id, name]) => `<button class="chip sm" data-jump="${id}">${name}</button>`).join("")}</div>
    ${parts.map(([id, , title, pic, text]) => part(id, title, pic, text)).join("")}
    <section class="g-part"><h2>Good to know</h2><div class="rows g-tips">
      <p><b>Subscriptions, rent and bills</b> add themselves on the day: put them in <a class="inline-link g-in" href="#/stats/fixed">Subscriptions and bills</a>, in Spending.</p>
      <p><b>Receipts</b> can be a photo or a PDF, in the same place.</p>
      <p><b>Friends without the app</b> can get a summary from Balances, or a PDF from the space's settings.</p>
      <p><b>If the app doesn't open</b>, check that Tailscale is on.</p></div></section>
    <button class="btn gold wide big" data-a="add">Add an expense</button>`;
  const show = (id) => {
    const [, , text, split] = GUIDE_SPLITS.find((x) => x[0] === id), r = splitAmounts(6000, split);
    view.querySelectorAll("[data-split]").forEach((b) => { const on = b.dataset.split === id; b.classList.toggle("on", on); b.setAttribute("aria-checked", on); });
    $("#g-result").innerHTML = `${[you, other, "Rui"].map((n, i) => leader(esc(n), money(r[i + 1]))).join("")}<p class="g-cap">${text}</p>`;
  };
  show("equal");
  view.onclick = (ev) => {
    const b = ev.target.closest("button");
    if (b?.dataset.split) show(b.dataset.split);
    if (b?.dataset.jump) $(`#g-${b.dataset.jump}`).scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
    if (b?.dataset.a === "add") expenseSheet({});
  };
}
