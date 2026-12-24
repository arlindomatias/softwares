# M2 step 3: shop and coins

User decisions: D4 (coins from daily care, a daily bonus for clean water and healthy animals,
selling animals back, a starting amount). Shop first sells animals; plants and ornaments come
with the layout editor (step 5).

## Core (done by the orchestrator: `core/economy.py`, tests `tests/test_economy.py`)

- `world.coins` (saved; a new tank starts with `config.START_COINS` = 60; an old save without
  coins also gets 60). Only core changes it.
- Catalogue: `economy.catalogue()` → `ShopItem(id, kind="animal", name, price, species,
  max_in_tank)`; `economy.stock_problems(world, item, n)` → reason or None;
  `economy.temperature_warning(world, species)` → advice or None; `economy.GROUP_MIN[id]`
  (schooling advice); `economy.SELL_FRACTION` = 0.5.
- Events: ui emits `BUY(item_id, n)` and `SELL(fish_id)`; core answers with
  `COINS(delta, balance, reason)` (also for rewards) or `SHOP_REFUSED(item_id, reason)`.
- Rewards (capped per tank day): feeding hungry fish +1 (3/day), cleaning real dirt (siphon near
  waste, scrubbing algae) +1 (4/day), water change ≥ 10 % +3 (1/day), daily bonus +5 at 20:00 if
  the water is clean and every animal is healthy. Nothing is paid while frozen or for days the
  game was closed.
- Scripted action for tests: `t:buy:item_id,n`.

## ui

- Coin balance always visible in the HUD (small coin icon + number, e.g. next to the clock),
  animated briefly on change; a toast for each `COINS` ("+3 · water change", "−25 · bought 5
  Golden pencilfish") and each `SHOP_REFUSED` ("Can't buy: at most 1 Betta (male) in this tank").
- Shop button in the toolbar (bag/basket icon) and key `B`: opens a shop panel (modal-ish,
  semi-transparent, closes with Esc / the button / clicking outside; Esc closes the shop before
  anything else). One row or card per item: name, scientific name (italic if the font allows),
  price, comfortable temperature range, a one-line note (from `species.notes`, shortened), badges:
  "group of N+" (`GROUP_MIN`), "land" / "amphibious" for habitat, how many are in the tank now;
  a warning line in amber when `temperature_warning` or `stock_problems` apply. Quantity − / +
  and a Buy button showing the total; disabled (greyed) when coins are short or a limit is hit,
  with the reason on hover. Scroll with the wheel if the list is taller than the panel. Keep the
  tank visible around the panel. No sprites from creatures (modules must not import each other):
  draw a small procedural silhouette or colour chip per kind using `species.colors`.
- Sell: in the shop panel a "Sell" tab or a sell tool (cursor with a coin): clicking an animal in
  the tank (nearest live animal within ~30 px of the click) asks for confirmation in a small popup
  ("Sell Neon tetra for 2 coins?") and emits `SELL(fish_id)`.
- Help overlay lines for `B` and selling. Rest mode hides all of it and ignores the keys. The
  toolbar right edge stays ≤ 1200 (shrink spacing if needed).
- ui update + draw ≤ 1 ms with the shop closed; with it open, ≤ 2 ms is fine.

## audio (later wave)

A soft coin sound on `COINS` (different for spending and earning), a muted "nope" on
`SHOP_REFUSED`.
