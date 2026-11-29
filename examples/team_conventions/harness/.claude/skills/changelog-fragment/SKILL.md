---
name: changelog-fragment
description: Record a change to shopkit's behaviour in the changelog. Use after fixing a bug, adding a feature, or removing something callers can use.
---

# Changelog fragments

`CHANGELOG.md` is built from fragment files at release time. Never edit it by hand.

For every change a caller of shopkit could notice, add one new file:

    changes/<short-slug>.<type>.md

- `<type>` is exactly one of `fix`, `feature`, `removal`.
- `<short-slug>` is lowercase words joined by hyphens, for example `cart-total-quantity`.
- The file holds one sentence, written for someone who uses shopkit, not for someone who reads the code.

Example: `changes/cart-total-quantity.fix.md` containing
`Cart.total now multiplies each price by its quantity.`

No fragment for changes a caller cannot notice: renames of local variables, comments,
docstrings, type hints, formatting, README edits. If you are not sure a caller could
notice, there is no fragment.
