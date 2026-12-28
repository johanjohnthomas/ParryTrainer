# Parry Trainer

A tray app that trains your reflex to parry in Deadlock. It runs in the background,
and every 30 seconds to 15 minutes it plays an attack sound. Press **F** within
1.2 seconds to parry.

- **Parry in time:** the parry sound plays, then Shiv says one of his parry lines while a "VICTORY!" image shows.
- **Too slow:** you hear yourself get hit, and the traumatized Mr. Incredible stares at you.

The attack you hear is picked at random:

| Attack | Chance |
|---|---|
| Heavy melee wind-up | 50% |
| Viscous – Puddle Punch | 25% |
| Baba – bench ground pound (stomp) | 25% |

Right-click the tray icon to change the parry key or the interval, fire a test alert, or quit.

## About this version

This is a modified version of **[apxsta/ParryTrainer](https://github.com/apxsta/ParryTrainer)** by
[apxsta](https://github.com/apxsta). The idea, the tray app and the original code are theirs,
and all credit for the concept goes to them.

We made this variant mainly because the original's reward and "secret" images include
suggestive pictures, which we didn't want popping up full-screen at random (on stream, at work
or with other people around). All of those images were removed and replaced. While we were at it,
we also fixed a crash, stopped the parry key from typing into other windows, and updated the
sounds to the ones currently in the game. The full list of changes is below.

## Changes from the original

- **Crash fix:** every popup used to start its own Tk instance on a new thread, which crashed Tcl
  (`tcl86t.dll`) after a parry. All windows now run on one UI thread.
- **No stray keypresses:** the parry key is swallowed only during the 1.2-second alert window,
  so it no longer types into whatever window has focus. It types normally the rest of the time.
- **Current sounds:** all game sounds come straight from Deadlock's own sound files, matched to the events
  the game uses (`Player.Melee.Hold.Shared`, `Player.Melee.Parry.Success.Shared`,
  `Damage.Receive.Melee`, `Viscous.Telepunch.Portal`, `Baba.Bench.Ground.Pound.Impact`).
- **Baba's stomp** added as a new attack.
- **No suggestive images:** all of the original popup images were removed. Misses now show Traumatized
  Mr. Incredible, and parries show Shiv saying "VICTORY!".
- **Images keep their shape:** they are scaled to fit the screen instead of being stretched.
- **"Test alert now"** added to the tray menu.
- **Logging:** the app writes `ParryTrainer.log` (starts, alerts, quits and any crash details).
- **Bug fix:** the original script contained the program twice, so choosing Quit started the old version.

## Running from source (Windows)

```powershell
py -3.12 -m venv venv
venv\Scripts\pip install -r requirements.txt
venv\Scripts\pythonw ParryTrainer.py
```

`pythonw` runs it without a console window. The images and sounds must sit next to `ParryTrainer.py`.

To build a single `.exe`: `venv\Scripts\pip install pyinstaller`, then `venv\Scripts\pyinstaller ParryTrainer.spec`.

## Customizing

Everything is in the lists near the top of `ParryTrainer.py`:

- `ALERTS`: the attack sounds and how often each one plays.
- `LOSE_IMAGES` / `PAIRS_WIN`: the images (and Shiv voice lines) shown, how long they stay up, and their weights.
- `RESPONSE_TIME`, `MIN_INTERVAL`, `MAX_INTERVAL`: the timing.

Every file named in these lists must exist, or the app will not start.

## Credits

- Game sounds and the Shiv render: Deadlock © Valve Corporation. The sounds were extracted from the game files, and the render comes from the
  [Deadlock Wiki](https://deadlock.wiki/Shiv/Gallery).
- Mr. Incredible images: Disney/Pixar, via the
  [Traumatized Mr. Incredible](https://knowyourmeme.com/memes/traumatized-mr-incredible) meme.
- Original app, concept and code: [apxsta/ParryTrainer](https://github.com/apxsta/ParryTrainer) by apxsta.

This is a fan project with no affiliation to Valve, Disney or Pixar.
