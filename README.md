# Anki Card Generator

Turn your Excel list into a ready-to-import Anki deck, with dictionary meanings, examples and pronunciation. Start with words alone, or add typing, speaking, listening and gap exercises in the same workbook.

[راهنمای فارسی](README_fa.md) · [Technical guide](TECHNICAL.md) · [Release notes](CHANGELOG.md) · **v5.12.0**

## How it works

**Excel → selected dictionaries and audio → Anki deck → Anki / AnkiDroid**

The application reads your workbook, gathers content from the sources you enable, and builds cards with a shared style and dark mode. Successful dictionary results and media are cached for reuse. If a source fails, available results are still saved and issues are reported.

Norwegian and English have dedicated dictionary sources. Other languages can be used for exercises or compatible translation sources; choose the languages in `config.toml`.

## Build your first deck

Requires **Python 3.11+**. Download or clone this repository, then open a terminal in its folder.

**1. Install once**

```powershell
python -m pip install -r requirements.txt
python -m playwright install chromium
```

**2. Add your words**

Copy `Template.xlsx` to `Input.xlsx`. Enter words below the `Word` header; the other columns can stay empty. A workbook with only a `Word` column also works.

Or skip Excel: a plain `.txt` file with one word per line, and nothing else in it, works too (`input.file = "words.txt"`). Card types, tags and answers need a workbook.

![One-column Excel input and optional exercise columns](docs/images/excel-input-guide.png)

The German, Norwegian and French entries above illustrate the layout. Languages are configured for the run, not detected per row.

**3. Choose your settings**

Edit the existing sections in **`config.toml`**:

| Setting | What to choose |
| --- | --- |
| `input.file` | Your Excel file, such as `Input.xlsx`, or a `.txt` file with one word per line |
| `language.source` | Vocabulary language: `no` for Norwegian or `en` for English |
| `sources.*.enabled` | The dictionaries you want on your cards |
| `anki.deck_name` | Your deck name (keep several under `[anki.saved_decks]` and switch between them) |
| `anki.tags` | Tags for every card of the deck, with commas between them (`"Kapittel3, A2"`; `::` nests); empty for none |
| `anki.subdecks` | `true` puts each card in a subdeck named after the first tag of its row, or else the first of `anki.tags`; `false` (default): one deck |
| `anki.subdeck_tags` | Which tags make a subdeck, with commas between them (`"A1, Kapittel*"`); empty: every tag |
| `anki.compact_decks` | IDs of decks to share (`[2059400452]`): their normal cards have only the fields Word, Front, Back and Info instead of one for each dictionary. Choose before the first import |
| `input.max_words` | `3` for a small trial; `0` for the full list |
| `output.formats` | Add `"report"` for a PDF and PNG run report (counts, every word, all settings) |
| `input.first_row` / `input.last_row` | Only these Excel rows, e.g. `10` to `50`; `0` = no limit. A range without words stops the run with an error |

The distributed configuration enables only **Lexin Bokmål–English**. For English, set the source language to `en` and enable compatible sources such as Cambridge, Oxford or Fastdic. Changing the language does not enable dictionaries automatically. Fastdic word forms (*ran*, *runs*, *running*) are answered from the saved result of the base word (*run*) when Fastdic cannot be reached; `sources.fastdic.offline_forms = true` does so without asking Fastdic. Oxford does the same (*went*, *children* → *go*, *child*; `sources.oxford.offline_forms`). Fastdic and Oxford cards group the meanings by part of speech, each in its own colour, under the headword's pronunciation and other forms; Fastdic cards then add word family, English meanings with synonyms and antonyms, collocations, phrasal verbs and idioms, each of which can be left out of cards (`sources.fastdic.word_family`, `english`, `collocations`, `phrasal_verbs`, `idioms`; saved words always keep every part), and `sources.fastdic.english_only` makes them English only. Oxford cards are English only and end with the entry's idioms and phrasal verbs. Cambridge cards have the same design: parts of speech in colour under Cambridge's guide words, numbered meanings with examples, then idioms, phrasal verbs and the American and Business English meanings. Lexin can give Persian or Ukrainian instead of English: set `sources.lexin.translation` (Dictionaries page → *Translation language*); cards keep the same fields and each card holds one language.

Prefer forms over editing text? Run `python main.py --gui` to open a settings window in your browser. It edits the same `config.toml` (comments are kept): choose the workbook with **Browse…**, switch or add decks, turn and reorder dictionaries, look words up on the **Dictionary** page, browse, export and tidy the dictionary cache on the **Database** page, download the input template, back up or import settings, and use **Check**, **Run**, **Skip word** and **Stop**, which start the same commands as below. The window is available in English and Persian, with a calm and a classic theme, light or dark (choose at the bottom of the side bar). Keep the terminal open while you use it.

Tip: in VS Code, install the recommended **Even Better TOML** extension for colored, validated `config.toml` editing.

**4. Generate and import**

```powershell
python main.py --check
python main.py
```

Open the generated **`.apkg`** file from `Output` in Anki or AnkiDroid. It includes the card templates and referenced media. When updating an existing deck, keep your deck/model IDs fixed, regenerate and import the new package.

To only check an Excel list and fill the dictionary database (no deck), run `python main.py --database-only` or use **Database only** in the GUI: every word is looked up exactly like a run and saved, and only the run report is written.

To look several words up at once, set `runtime.parallel_lookups` to 2 to 10 (also changeable during a run, next to Stop; the parallel lookups card on the Advanced page can be saved during a run too, and new proxies are used from the next word). Faster, but dictionary sites may block fast lookups; `runtime.worker_proxies` can send a worker through a proxy such as v2rayN (`socks5://127.0.0.1:10808`). Each word in the log says which worker looked it up, or that it was saved before. `runtime.random_delay` adds a random 0-1 s to the pause between words. When a site answers *too many requests* (HTTP 429), the run waits `runtime.rate_limit_wait_minutes` (0.5, then 1, then 2 minutes; up to 30) and tries again; a word still refused keeps its card and is tried once more at the end of the run. Each worker's **Test** button (and **Test all**) shows the time of each dictionary and the IP address the sites see through that connection, so two workers on one address stand out. A worker whose words fail 3 times in a row (a proxy that stopped working, for example) is set aside for 5 minutes and then tries again (longer if it keeps failing); the others go on, and its words are tried again by them. A run stops only when every connection fails.

**Worker tests and Telegram reports** (Advanced page): while a run started from the GUI goes on, every worker is tested every 10 minutes (shown in its row and in the log), and a Telegram group can get a report every 15 minutes: progress, speed, time left, each worker's test and IP, problems and the last log lines, plus a message when the run starts and ends or a worker test fails. Make a bot with @BotFather, add it to the group, send a message there, then paste the bot's token, press **Find group** and **Save**. The token is kept in `.env`, not in `config.toml`.

On the **Database** page, *Export* → **Lexin base words (each once)** gives every saved Lexin base word once, ready to use as an input workbook; **Lexin in other languages** saves those base words in Persian or Ukrainian too; **Recordings of words not found** deletes recordings no card needs.

## Add more when you need it

Each Excel row becomes one card. Leave `Type` blank for vocabulary, or choose an exercise:

| Type | What you practice |
| --- | --- |
| `type` | Type the answer and compare it in Anki |
| `sentence` | Say a sample answer, then check it yourself |
| `gap` | Fill one or more `[...]` blanks |
| `listen` | Listen first, then reveal the text |
| `reverse` | See the meaning (*to read*) and recall the word: write the meaning in `Word` and the word (*lese*) in `Answer`; the back shows its dictionary card. Several words go on one card with `;` between them (*fast* → `rask; fort`) |

`Tag` organizes cards, `Answer` supplies exercise answers, and `Meaning` adds an optional personal meaning (Excel formatting is kept; `[meaning] html = true` allows tables and links). Set exercise languages in `[practice]`; see the [exercise rules](TECHNICAL.md#exercise-cards) for required answers and examples.

You can also enable images, select and reorder dictionaries, and export a playable HTML preview or spreadsheet reports. All everyday settings live in `config.toml`; launch with `main.py`.

The GUI's **Dictionary** page looks a word up like a dictionary website, and also searches inside everything you have saved: compounds, idioms and examples (*bokorm* is found in *bok*), phrases in any form (*komme igjen* → *kom igjen!*), and meanings, so typing Persian finds the Norwegian or English word (*کتاب* → *book*). The first time the GUI is opened it makes a backup copy of each database and builds the search index in the background ([details](TECHNICAL.md#full-text-search-index)).

## Need help?

Run `python main.py --check` to validate your setup. For a missing browser, repeat the Chromium installation command above. Source failures are recorded in `Output/*_errors.json`.

To use the saved dictionary data from your own programs (a bot or a website), see the [database guide](docs/database.md).

Each database keeps its recordings in its own folder, `Audio/<database file name>` (for example `Cache/dictionaries-English.sqlite3` → `Audio/dictionaries-English`); every recording is also kept inside the database itself, so copying the database file alone is enough (missing files are written back from it when needed). Run `python main.py --pack-audio` once to put the recordings already in these folders into their databases. Recordings saved by versions before 5.20 in the shared `Audio` folder are sorted into these folders once with `python main.py --split-audio` (add `--dry-run` to only see what would move).

See the [technical guide](TECHNICAL.md) for the dictionary catalog, advanced settings, audio, Anki compatibility, troubleshooting, cache maintenance and development. Version changes and migrations are in the [release notes](CHANGELOG.md).
