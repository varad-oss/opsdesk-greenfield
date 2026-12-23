# Browse shows every ticket and how many each view holds

**Type:** additive · **Owner:** M2 · **Contract sections:** 9.1

- `GET /views` (staff) → `list[ViewCount]`, `ViewCount {view, count}`: unfinished tickets in `all`, then
  `region:{region}` for every region, then `intent:{code}` for every type of request, zeros included. Each count is
  the length of that view for the same principal, under the same row-level security.
- New view `GET /views/all`: every unfinished ticket.
- `GET /views/region:global` is now every region, the same tickets as `all`. No agency or hotel is in the region
  `global`, so no ticket ever was and the view was always empty. The `region` filter of `GET /tickets` and of the
  exports is unchanged.
- `/ops/browse` opens on "All tickets" and shows the count beside each choice.
