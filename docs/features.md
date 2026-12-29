# Features

What the app does today, from the user's side. Keep this in sync with every release.

## Spaces
Everything lives in a space. The first start creates them:
- **Us**: both people together (when the add-on has exactly two people).
- **Personal**: one each, only its owner sees it.
- **Trips and groups**: "New trip or group" on Home. Name, icon, currency, who is in. People without the app are just a name; whoever has the app adds expenses for them.

A trip can be archived when it is over; it stays readable at the bottom of Home. Somebody can leave once settled up; their old expenses stay.

## Home
What you spent this month against last month up to the same day, the spaces with who owes whom, and the latest expenses. The gold + adds an expense from any page, already in the space you are looking at.

## Adding an expense
1. **Amount**, with comma or point.
2. **What for**. Titles used before are offered as you type and bring their category; new ones get a category guess ("Farmácia" is Health).
3. **Save**.

The rest has a default and one tap to change it: "Paid by **you** and split **equally**", category, date. Behind "Note, receipt, repeat, income": a note, photos or PDF of the receipt, repeating, and income or refund.

- **Save** is at the top right of the form, so the keyboard never covers it, and every field fits in sight while you type.
- **Paid by** one person or several, each with their part.
- **Undo** shows after saving. No confirmation dialogs.
- The space's last currency is offered first, so a trip abroad stays in its currency.

## Splitting
| Split | Use |
|---|---|
| Equal | Between everybody, or only the people ticked |
| Amount | Type what somebody owes; whoever is left empty shares the rest |
| % | 60/40 |
| Shares | A couple counts as 2, a child as 0,5 |
| Items | Each line of the bill to who had it. Tip, tax, delivery or a discount is spread in proportion |

- What each person owes shows while you type, and it is exactly what gets saved.
- Cents that do not divide go to a different person from one expense to the next, so nobody always pays the extra one.
- **Save this split** keeps it as a button for this space. **Always split like this** makes it the default (the couple's 60/40, for instance).

## Other currencies
Pick the currency next to the amount. The app uses the central bank reference rate of that day. If the card statement says something else, type what the bank charged and that wins. Without internet it uses the closest known rate, or asks.

## Balances and settling up
- Balances per person, with how each one is made (paid, their share, payments) on tap.
- **To settle up**: the fewest payments that bring everybody to zero. In the space's settings it can be "Who owes whom" instead, following each expense.
- **Mark paid** records the payment, whole or in part. Each person can leave an MB WAY number or IBAN, shown to whoever pays them.
- **Send the summary** opens the phone's share sheet with a short text, for the group chat.

## Spending
- **Yours**: your share of the shared expenses plus your personal ones. A dinner of 60 € split in two counts 30 €. Payments between people never count.
- **The two of you**: everything in "Us".
- 12 months as columns, tap one to open it. Categories as bars, tap one to see its expenses. Personal income (salary) shows apart.
- Every space has its own Spending tab, by category, person and month.

## Search
Over every space, by title, note, person, item or amount, without caring about accents. Filter by category and month.

## Subscriptions and bills
From Home, or in Spending from the card under the chart: what they cost a month and which one is next. Everything that repeats, in every space you are in.
- **What it costs you a month and a year**: your share only, each one spread evenly. 120 € a year count 10 € a month here, and 120 € in Spending on the day they are paid. Subscriptions apart from rent, bills and the rest.
- **Still to come** and **paid** this month, what comes **later**, and what is **stopped**.
- **Add subscription or bill**: like an expense, with how often and the next payment. It becomes an expense by itself on that day, not before. A day in the past also adds the payments since then.
- Tap one to change the price, the dates, who pays or the split, from the next payment on. The old price stays in sight for two months.
- **Stop** and **Resume**: what fell in between is not added, since it was not paid. A stopped one can leave the list; its expenses stay.
- In another currency, in euros at today's rate.
- Repeating income does not show here.

## Repeating
Any expense can also repeat when you add it, behind "Note, receipt, repeat, income": it shows in the list above too.
Every week, 2 weeks, month, 3 months or year, with an optional end. The 31st becomes the last day of shorter months. Editing one can change the next ones too. Stop or resume them in Subscriptions and bills, or in the space's settings.

## History and undo
Each space keeps who added, changed or deleted what and when, with Undo on the last change of each expense. Deleted expenses can be brought back in Me.

## Without a connection
New expenses wait on the phone and are sent, once, when the Pi is reachable. On the HTTPS address the app also opens and shows the last copy of what you had seen.

## Taking the data out
Per space: spreadsheet (CSV that opens right in a Portuguese Excel) and PDF statement for people without the app. In Me: everything as JSON. For scripts: the [API](api.md).

## People and privacy
- Under the Home Assistant panel, the person is the one logged in. On Tailscale it is the owner of the phone, once `logins` is filled in. Otherwise the app asks once.
- With a proven identity, nobody opens another person's personal space, by any route.
- The home Wi-Fi alone does not open the app: guests may use it too.

## Help
"How to use" in Me, next to the API documentation: one page with a picture and two sentences for each thing the app does, and a dinner to split in every way by tapping. Works offline too.

## Look
Light and dark follow the phone. Big targets, readable contrast, names on every control: checked on every screen by the tests.
