---
title: Safety
description: What DeckHA refuses to do, and what you have to protect yourself.
---


Unlocking, disarming or triggering an alarm panel (arming is not guarded), opening valves and opening covers of class garage, gate or door are
**refused**, unless the control asks for a long press with `hold: true` (see [long press](../keys/#long-press)). This looks only
at the entity on the control: a scene, script, automation or a cover without a device class can
still open things, so protect them yourself.

<div class="pictures">
<figure><img class="screen" src="/deckha/deck/state-guarded.png" alt="A garage key with a blue corner" width="140" height="140" loading="lazy" /><figcaption>A guarded key.</figcaption></figure>
<figure><img class="screen" src="/deckha/deck/state-hold.png" alt="The garage key while held" width="140" height="140" loading="lazy" /><figcaption>Held, not yet run.</figcaption></figure>
</div>

If the Home Assistant URL starts with http://, the token travels unencrypted. Keep DeckHA and Home
Assistant on your trusted local network, and do not expose the web editor to the internet.

If Home Assistant rejects the token, DeckHA does not retry: it waits for a new one from the web
editor or, with the editor off, exits with status 3.
