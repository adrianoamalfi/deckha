---
title: Pages
description: More pages and sub-pages.
---


The keys, knobs and buttons at the top of the file are the first page. Further pages go under
`pages`, and a key or button moves between them with `page:` instead of `tap:`:

```yaml
keys:
  0_2: {page: "media"}                  # opens the sub-page below
buttons:
  0: {page: previous}
  1: {page: next}
pages:
  climate:
    title: "Climate"
    keys:
      0_0: {tap: {entity: "climate.living_room"}, hold: true}
  media:
    title: "Media"
    sub: true
    keys:
      0_1: {tap: {entity: "media_player.room", service: media_previous_track}}
      0_2: {tap: {entity: "media_player.room"}}
      0_3: {tap: {entity: "media_player.room", service: media_next_track}}
      1_1: {tap: {entity: "media_player.room", service: volume_down}}
      1_2: {tap: {entity: "media_player.room", service: volume_up}}
```

<figure class="wide"><img class="screen" src="/deckha/deck/board-lamps.png" alt="A sub-page: a Back key and three lamps that are on" width="1100" height="672" loading="lazy" /><figcaption>A sub-page of lamps, with Back as its first key.</figcaption></figure>

<figure class="wide"><a href="/deckha/editor/pages.webp" title="Open the full picture"><img class="shot" src="/deckha/editor/pages.webp" alt="The menu of a page in the web editor: rename or remove, move left, move right, duplicate" width="2560" height="1720" loading="lazy" /></a><figcaption>The menu of a page in the web editor.</figcaption></figure>

- `next` and `previous` go round the pages in the order of the file; sub-pages are not part of
  the round.
- A sub-page (`sub: true`) is opened by naming it. Its first key is always **Back**; `next` and
  `previous` also go back, and without a touch for 30 s the deck returns by itself.
- Knobs and buttons are the same on every page, unless a page has its own `dials` or `buttons`
  for some of them.
- A key that opens a sub-page has a small `›` in its corner.
- Keys pressed while a new page is still being drawn are ignored.
- `pages.home` can only give the first page a `title` and a `window`.
