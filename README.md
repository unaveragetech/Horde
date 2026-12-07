# Horde

**Learn and play Magic: The Gathering Commander against three AI opponents.**

[**Download for Android**](https://github.com/unaveragetech/Horde/releases) · [Website](https://unaveragetech.github.io/Horde/) · [Install guide](https://unaveragetech.github.io/Horde/install.html) · [Report a problem](https://github.com/unaveragetech/Horde/issues)

![The Horde table: four players, the stack and the commander damage tracker](docs/img/table.png)

## The idea

Commander is a friendly four-player way to play Magic, and a hard one to learn: a 100-card deck, three opponents and a lot of rules. Horde gives you a table where the rules are enforced for you, three AI players to sit with, and a tutor that explains what is happening and why.

## What changed

This repository started as a Magic card database manager. It is now mainly the Horde game:

- **Full rules** through the XMage engine: the stack, layers, combat, commander tax and commander damage
- **Coach and tutor**: every option explained, with warnings before costly mistakes
- **Learning tools**: a hands-on lesson, a screen tour and a searchable rules reference
- **Decks**: community-sourced decks, card research and a guided deck builder with partner commanders
- **Watch mode**: four AIs play while you follow along
- **Sound**: effects for game actions, music that follows the game, and table ambience
- **Android app** (beta): the whole game runs on the phone

The database manager is still here: see [Documentation/database_manager.md](Documentation/database_manager.md).

## Play on Android

Android 10 or newer. Download the APK from [Releases](https://github.com/unaveragetech/Horde/releases) and follow the [install guide](https://unaveragetech.github.io/Horde/install.html). It is a beta: strong AI settings are slow and use a lot of memory.

## Run on a computer

This is for developers. You need Python 3, JDK 17 or newer, Maven, and the XMage 1.4.63 jars installed in your local Maven repository (`~/.m2`). XMage is not included in this repository.

```bash
git clone https://github.com/unaveragetech/Horde.git
cd Horde
cd bridge && mvn -q package && cd ..
python -m mtgengine.scryfall     # once: card text and rulings for the tutor
python -m mtgengine.xmweb        # opens the table in your browser
```

The first game builds a card database in `bridge/run/db`, which takes several minutes. Do not stop it part way.

`python -m mtgengine.xmweb --human none` lets you watch four AIs.

A fresh clone uses sounds generated in the browser. The Android release also contains recordings from Pixabay, which are not stored here.

## Layout

| Folder | Contents |
|---|---|
| `bridge/` | Java bridge to XMage, and the bundled decks |
| `mtgengine/` | Python server, tutor, deck builder and web interface |
| `android/` | Android app (Chaquopy) |
| `docs/` | Website |
| `tests/` | Tests: `python -m pytest tests/test_mtgengine.py tests/test_xmbridge.py` |

More detail: [Documentation/mtg_engine.md](Documentation/mtg_engine.md).

## Credits

Rules engine: [XMage](https://github.com/magefree/mage) (MIT licence). Card images and data: [Scryfall](https://scryfall.com/). Community decks: [Archidekt](https://archidekt.com/).

Horde is unofficial Fan Content permitted under the Fan Content Policy. Not approved/endorsed by Wizards. Portions of the materials used are property of Wizards of the Coast. ©Wizards of the Coast LLC.
