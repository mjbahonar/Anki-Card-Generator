<div align="center">

# Anki Card Generator: vocabulary decks for any language

**Turn an Excel or text word list into a complete Anki deck, with meanings, pictures and pronunciation audio. For Norwegian and English also full dictionary entries, with example sentences and inflection tables.**

[![Release](https://img.shields.io/github/v/release/mjbahonar/Anki-Card-Generator)](https://github.com/mjbahonar/Anki-Card-Generator/releases)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

**English** · [فارسی](README_fa.md)

[Quick start](#quick-start) · [Tutorial](docs/guide.md) · [Ready-made decks](#ready-made-decks) · [Release notes](CHANGELOG.md)

<img src="docs/images/cards.png" alt="Anki flashcard for the Norwegian word bok: the front, and the back with its meaning, inflection table and audio in light and dark mode" width="820">

</div>

Anki Card Generator is a free, open-source Python program for language learners. You write the words in Excel or a text file; it looks them up in the dictionaries you choose and makes an `.apkg` file for Anki and AnkiDroid. Use it to learn Norwegian (Bokmål or Nynorsk) with English, Persian or Ukrainian meanings, to learn English, or for any other language with Google Translate.

## Features

- **14 sources**, including Lexin, Bokmålsordboka, Oxford, Cambridge and Fastdic, for Norwegian and English words; Google Translate, pictures and text-to-speech for other languages
- **Pronunciation** from dictionary recordings or Google text-to-speech
- **Seven card types**: vocabulary, typing, speaking, listening, fill in the blank and two kinds of recall
- **Seven card styles**, each in light and dark
- **Inflected forms**: *gikk* finds *gå*, and a word that can be several things lists them all; tap one to go to its entry
- **Settings window** in English and Persian, with three looks (Calm, Classic and macOS), so you don't have to edit files
- **Saved lookups**: a word that was found once is not downloaded again

## Quick start

Download or clone this repository.

**1. Start it.** On Windows, double-click `Start.bat`. On other systems, or in a terminal, install [Python 3.11 or newer](https://www.python.org/downloads/) and run this in the program's folder:

```powershell
python main.py --gui
```

The first start downloads what is missing: the Python packages, then a browser for reading the dictionaries (Chromium, about 320 MB). `Start.bat` also offers to install Python if you don't have it. The **Setup** page of the window shows the progress. If you would rather use the Chrome or Edge you already have, press **Stop** there and choose it under *Browser to use*.

**2. Add your words.** On the Setup page, press **Make it from the template** and write your words under `Word` in the new `Input.xlsx`. The other columns are optional. You can also choose a file of your own.

**3. Press Run.**

The Setup page also has every file and folder the program uses (database, audio, output, Anki media, card style), and switches for an icon in the Start menu or on the desktop. To keep it on the taskbar, right-click it in the Start menu and choose **Pin to taskbar**. Its console window starts minimized; closing it closes the program.

**4. Import the deck.** Open the `.apkg` file from the `Output` folder in Anki or AnkiDroid.

The default settings are for Norwegian words with English meanings from Lexin. For English words or other dictionaries, see the [tutorial](docs/guide.md#choose-languages-and-dictionaries).

<img src="docs/images/settings-window.png" alt="Settings window of Anki Card Generator with the list of dictionaries" width="820">

## Card types

Set the `Type` column of a row to turn it into an exercise. [How to write each type](docs/guide.md#exercise-cards)

<img src="docs/images/exercises.png" alt="Anki exercise cards: recall, typing, fill in the blank, speaking and listening" width="100%">

## Card styles

<img src="docs/images/card-styles.png" alt="The same Anki card in seven card styles, and one of them in dark mode" width="820">

## Ready-made decks

Made with this program and ready to import:

| Deck | Cards | Download |
| --- | --- | --- |
| [NTNU NOW1 vocabulary](Created%20Decks/NTNU-NOW1/readme.md) | 1284 Norwegian words, by lesson | [`.apkg`](https://github.com/mjbahonar/Anki-Card-Generator/raw/main/Created%20Decks/NTNU-NOW1/NOW1.apkg) · [AnkiWeb](https://ankiweb.net/shared/info/630357078) |
| [Norwegian irregular verbs](Created%20Decks/Norwegian%20Irregular%20Verbs/readme.md) | 72 verbs, most frequent first | [`.apkg`](https://github.com/mjbahonar/Anki-Card-Generator/raw/main/Created%20Decks/Norwegian%20Irregular%20Verbs/Norwegian%20Irregular%20Verbs.apkg) · [AnkiWeb](https://ankiweb.net/shared/info/1268460783) |

## Requests and shared decks

- **Want another language or dictionary?** [Open an issue](https://github.com/mjbahonar/Anki-Card-Generator/issues/new) with the language or the dictionary's address.
- **Made a deck with this program?** If you would like to share it, [open an issue](https://github.com/mjbahonar/Anki-Card-Generator/issues/new) and attach the `.apkg` file (zipped) or a link to it, and we can add it to the ready-made decks above.

## Questions

**Does it work with AnkiDroid and AnkiMobile?** The deck is a normal `.apkg` file, which Anki on the computer, AnkiDroid and AnkiMobile can all import.

**Can I make Norwegian Anki cards with Persian meanings?** Yes. Choose Persian (or Ukrainian) as Lexin's translation language.

**Can I use it for Spanish, German or another language?** Yes. Set the source language and turn on Google Translate, and pictures if you like; you can also write your own meanings in Excel. The full dictionaries are for Norwegian and English.

**Can I use it for English words?** Yes, with Oxford, Cambridge, Fastdic and others. See the [tutorial](docs/guide.md#choose-languages-and-dictionaries).

**Do I need an account or an API key?** No.

## Documentation

- [Tutorial](docs/guide.md): from the word list to the finished deck
- [Technical guide](TECHNICAL.md): every setting, troubleshooting and development
- [Database guide](docs/database.md): use the saved dictionary data in your own programs

## License

The code is under the [MIT License](LICENSE). Dictionary content and recordings belong to their publishers.
