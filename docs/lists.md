# Lists

"Add milk and eggs to the shopping list." "We're out of coffee." "What's
on the list?" "Got the milk." "Put call the dentist on my to-do list."

Luna keeps your lists in `agent/lists.db`: a shopping list, a to-do list,
and any other you name ("add tent pegs to the camping list"). Groceries,
grocery list and shopping are all the shopping list; to do, todo and
tasks are the to-do list.

- **`list_add`** puts things on a list. Something already on it isn't
  added twice.
- **`list_show`** reads a list, or which lists there are and how long
  each is.
- **`list_change`** ticks items off ("got the milk"), puts one back,
  removes one added by mistake, or clears the list.

Ticked items stay for a day, crossed out, so "what did I get?" still
works and one ticked by mistake comes back. After that they go. Adding
something you ticked off earlier puts it back on.

## At the store

A paired [relay station](stations.md) has a **Lists** link at the top of
Luna's page (or go to `/lists` on the station's address). Every list is a
tab, with a box to tick per item and a box to add one. Changes show up
everywhere straight away: tick the milk at the store and the next prompt has it; ask
the agent to add bread and it appears there too.

The station server only answers on your home network. Away from home,
reach it through a VPN like Tailscale with your home subnet shared.
