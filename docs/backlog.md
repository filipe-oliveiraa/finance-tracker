# Backlog

Ideas in rough order of value. Remove what is done (it goes to `features.md`).

## Next
- **Import from Tricount and Splitwise** (their exports), dry run first, undoable per batch.
- **Notice before a yearly payment**, a few days ahead, by HA notification. Off by default; the add-on would need access to the HA API.
- **Monthly budgets** per category, with how much is left. Only if people set the numbers themselves.
- **Notification when the other person adds an expense** in "Us" (HA companion app, like gym-tracker's rest push). Off by default.

## Later
- Read the receipt photo into items (OCR on the Pi, no cloud).
- Restore a snapshot from inside the app (today: HA backup restore).
- Year in review.
- Home Assistant sensor with the balance.

## Rejected
- Reading transactions from the bank: see decisions, "Subscriptions are typed". If it ever returns: as suggestions to accept, never as expenses by themselves. GoCardless Bank Account Data takes no new accounts; Enable Banking is free for one's own accounts.
- Accounts, invitations, public links: the network is the boundary.
- Automatic spending advice: people set their own goals.
