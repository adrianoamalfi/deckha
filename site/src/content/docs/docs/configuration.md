---
title: Configuration
description: The keys.yaml file, for those who prefer writing it.
---


The web editor does all of this from a browser. By hand:

1. In Home Assistant create a long-lived access token (your profile, *Security*).
2. Write a `keys.yaml` and keep it private (`chmod 600 keys.yaml`):

   ```yaml
   home_assistant:
     url: "http://homeassistant.local:8123"
     token: "YOUR_LONG_LIVED_ACCESS_TOKEN"
   keys:
     0_0:
       label: "Desk"
       tap: {entity: "light.desk"}
   ```

3. Look up entity ids (lights, switches and toggle helpers) and start:

   ```bash
   deckha -c keys.yaml --list-entities
   ```

   ```bash
   deckha -c keys.yaml
   ```

Without a usable address or token DeckHA starts anyway and waits for the web editor, unless the
editor is off (`--web-port 0`).

DeckHA checks the file when it starts: an unknown or misspelt setting, a wrong type or a key written
twice stops it with a message naming the file and the place. Extra names inside `tap`, `press` are
passed to the service as data.

`tap.service` is optional: the default depends on the domain (`toggle` for lights and switches,
`turn_on` for scenes and scripts, `press` for buttons). See
[`examples/keys.yaml`](https://github.com/adrianoamalfi/deckha/blob/main/examples/keys.yaml). The format and the key layout are provisional.
