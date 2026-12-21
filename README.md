<div align="center">

# Anki Card Generator

**Turn a simple word list into a complete Anki deck, with dictionary meanings, examples and pronunciation.**

[![Release](https://img.shields.io/github/v/release/mjbahonar/Anki-Card-Generator)](https://github.com/mjbahonar/Anki-Card-Generator/releases)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

**English** · [فارسی](README_fa.md)

[Quick start](#quick-start) · [Tutorial](docs/guide.md) · [Ready-made decks](#ready-made-decks) · [Release notes](CHANGELOG.md)

<img src="docs/images/cards.png" alt="A card made from the word bok: the front, and the back in light and dark mode" width="820">

</div>

You write the words in Excel or a text file. The program looks them up in the dictionaries you choose and makes an `.apkg` file for Anki and AnkiDroid.

## Features

- **14 sources**, including Lexin, Bokmålsordboka, Oxford, Cambridge and Fastdic, for Norwegian and English words
- **Pronunciation** from dictionary recordings or Google text-to-speech
- **Six card types**: vocabulary, typing, speaking, listening, fill in the blank and recall
- **Seven card styles**, each in light and dark
- **Settings window** in English and Persian, so you don't have to edit files
- **Saved lookups**: a word that was found once is not downloaded again

## Quick start

You need [Python 3.11 or newer](https://www.python.org/downloads/). Download or clone this repository and open a terminal in its folder.

**1. Install** (once)

```powershell
python -m pip install -r requirements.txt
python -m playwright install chromium
```

**2. Add your words.** Copy `Template.xlsx` to `Input.xlsx` and write your words under `Word`. The other columns are optional.

**3. Open the settings window** and press **Run**.

```powershell
python main.py --gui
```

**4. Import the deck.** Open the `.apkg` file from the `Output` folder in Anki or AnkiDroid.

The default settings are for Norwegian words with English meanings from Lexin. For English words or other dictionaries, see the [tutorial](docs/guide.md#choose-languages-and-dictionaries).

<img src="docs/images/settings-window.png" alt="The Dictionaries page of the settings window" width="820">

## Card types

Set the `Type` column of a row to turn it into an exercise. [How to write each type](docs/guide.md#exercise-cards)

<img src="docs/images/exercises.png" alt="Exercise cards: reverse, type, gap, sentence and listen" width="100%">

## Card styles

<img src="docs/images/card-styles.png" alt="The same card in the seven styles, and Colours in dark mode" width="820">

## Ready-made decks

Made with this program and ready to import:

| Deck | Cards | Download |
| --- | --- | --- |
| [NTNU NOW1 vocabulary](Created%20Decks/NTNU-NOW1/readme.md) | 1284 Norwegian words, by lesson | [`.apkg`](https://github.com/mjbahonar/Anki-Card-Generator/raw/main/Created%20Decks/NTNU-NOW1/NOW1.apkg) · [AnkiWeb](https://ankiweb.net/shared/info/630357078) |
| [Norwegian irregular verbs](Created%20Decks/Norwegian%20Irregular%20Verbs/readme.md) | 72 verbs, most frequent first | [`.apkg`](https://github.com/mjbahonar/Anki-Card-Generator/raw/main/Created%20Decks/Norwegian%20Irregular%20Verbs/Norwegian%20Irregular%20Verbs.apkg) · [AnkiWeb](https://ankiweb.net/shared/info/1268460783) |

## Documentation

- [Tutorial](docs/guide.md): from the word list to the finished deck
- [Technical guide](TECHNICAL.md): every setting, troubleshooting and development
- [Database guide](docs/database.md): use the saved dictionary data in your own programs

## License

The code is under the [MIT License](LICENSE). Dictionary content and recordings belong to their publishers.
