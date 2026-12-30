# Tutorial

From a word list to a deck in Anki. For the quick version, see the [README](../README.md); for every detail, the [technical guide](../TECHNICAL.md).

[فارسی](guide_fa.md)

1. [Write your word list](#write-your-word-list)
2. [Choose languages and dictionaries](#choose-languages-and-dictionaries)
3. [Name your deck](#name-your-deck)
4. [Make the deck and import it](#make-the-deck-and-import-it)
5. [Exercise cards](#exercise-cards)
6. [Use it as a dictionary](#use-it-as-a-dictionary)
7. [Long lists](#long-lists)
8. [Database and recordings](#database-and-recordings)
9. [If something goes wrong](#if-something-goes-wrong)

Install the program first ([README](../README.md#quick-start)). Every setting is in `config.toml`. Change it in the settings window (`python main.py --gui`) or in a text editor; both edit the same file. Keep the terminal open while you use the window. In VS Code, the **Even Better TOML** extension colors and checks the file.

## Write your word list

Copy `Template.xlsx` to `Input.xlsx`. Each row becomes one card, and only `Word` is required.

![One-column Excel input and the optional columns](images/excel-input-guide.png)

The languages in the picture only show the layout. A run has one vocabulary language, which you set yourself; it is not detected per row.

| Column | What it is for |
| --- | --- |
| `Word` | The word, question or sentence |
| `Type` | Empty for vocabulary, or an [exercise type](#exercise-cards) |
| `Tag` | Anki tags, with commas between them |
| `Answer` | The answer of an exercise |
| `Meaning` | Your own meaning, shown first on the back. Excel formatting is kept; `[meaning] html = true` allows tables and links |

A `.txt` file with one word per line also works (`input.file = "words.txt"`), for vocabulary cards only.

To use part of the list, set `input.max_words` (`3` for a small trial, `0` for all) or `input.first_row` and `input.last_row`.

**File info**, next to the file on the Input page, shows how many words the file has, its first and last word, how far it is already done, and rows with a problem.

To add words to the same file over time, write the new ones below the old ones, press **Continue after the last word done** (Input page) and run; only the new words are made. Every run that makes a deck is remembered, for workbooks and text files. With `input.mark_last_row` on, that row also turns green in the workbook; if the workbook is open in Excel then, it is coloured the next time you press the button.

## Choose languages and dictionaries

Set `language.source` to the language of your words, then turn on dictionaries for that language. Changing the language does not turn dictionaries on.

| Your words | `language.source` | Dictionaries |
| --- | --- | --- |
| Norwegian | `no` | Lexin (on by default), Bokmålsordboka, Nynorskordboka, Dict.com |
| English, meanings in English | `en` | Oxford, Cambridge, Dictionary.com, Thesaurus.com, Google Dictionary |
| English, meanings in Persian | `en` | Fastdic, Faraazin, B-Amooz |

Google Translate and images work with either language. Cards show the dictionaries in the order of the **Dictionaries** page.

- **Lexin** can give Persian or Ukrainian instead of English: `sources.lexin.translation`.
- **Fastdic** cards can leave out parts such as collocations and idioms, or be English only: `sources.fastdic.english_only`.
- **Fastdic and Oxford** can answer forms like *ran* or *children* from the saved base word without asking the site: `offline_forms = true`.

See the [dictionary catalog](../TECHNICAL.md#dictionary-catalog) for all sources.

## Name your deck

| Setting | What it does |
| --- | --- |
| `anki.deck_name`, `anki.deck_id` | The deck. Give every deck its own ID, and change neither after the first import |
| `[anki.saved_decks]` | Several decks to switch between |
| `anki.tags` | Tags for every card, such as `"Kapittel3, A2"`; `::` nests |
| `anki.subdecks` | `true` puts each card in a subdeck named after its first tag |
| `anki.show_tags` | `true` shows each card's tags at the bottom of its back |
| `anki.subdeck_tags` | Only these tags make a subdeck, such as `"A1, Kapittel*"` |
| `anki.compact_decks` | IDs of decks you want to share: their vocabulary cards have only Word, Front, Back and Info. Choose before the first import |
| `style.file` | The [card style](../README.md#card-styles) |

## Make the deck and import it

In the settings window, press **Check**, then **Run**. Or in the terminal:

```powershell
python main.py --check
```

```powershell
python main.py
```

Check looks nothing up; it shows what a run would do. After the run, open the `.apkg` file from `Output` in Anki or AnkiDroid. It includes the recordings and the card design.

To update a deck, change the list, run again and import the new file. Keep the deck and model IDs the same, so Anki updates the cards instead of adding copies.

`output.formats` chooses the other files, such as an HTML preview, Excel, or a PDF and PNG report (`"report"`).

## Exercise cards

![Exercise cards](images/exercises.png)

| `Type` | `Word` | `Answer` | You practice |
| --- | --- | --- | --- |
| `type` | house | hus | Typing the answer; Anki compares it |
| `sentence` | Where do you live? | Hvor bor du? | Saying the answer, then checking it |
| `gap` | Jeg bor i [...]. | Oslo | Filling in the blank |
| `listen` | Jeg liker å lese bøker. | I like reading books. (optional) | Listening, then seeing the text |
| `reverse` | to read | lese | Recalling the word; the back is its dictionary card |
| `direct` | første | (empty) | Recalling the word: its meaning is found for the front, the word and its whole card are the back |
| `direct` | know | å vite; å kjenne (optional) | Recalling the words; the back has only them |

- For several blanks in one `gap` card, write one answer per line in the cell (Alt+Enter in Excel).
- For several words on one `reverse` card, put `;` between them: *fast* → `rask; fort`.
- For a `direct` card you only need the Norwegian word: write *første* in `Word`, leave `Answer` empty, and the card asks *first*. If you write an English or Persian meaning instead, the program takes the words from the Lexin words you have saved (*know* → *å vite, å kjenne, å kunne*). The log shows what it chose; write `Answer` yourself when you want other words. A word that is both Norwegian and English (*fast*) counts as Norwegian while `Answer` is empty.
- Set the exercise languages in `[practice]`.

More rules: [exercise cards](../TECHNICAL.md#exercise-cards).

## Use it as a dictionary

The **Dictionary** page of the settings window looks a word up and also searches everything you have saved: compounds, idioms, examples and meanings. *komme igjen* finds *kom igjen!*, and typing *کتاب* finds *book*. The first time the window opens, it makes a backup of each database and builds the search index in the background.

## Long lists

- **Parallel lookups**: `runtime.parallel_lookups` looks 2 to 10 words up at once. It is faster, but sites may block fast lookups.
- **Proxies**: `runtime.worker_proxies` sends a worker through a proxy, such as `socks5://127.0.0.1:10808` for v2rayN. **Test** shows the speed and IP address of each connection.
- **Too many requests** (HTTP 429): the run waits and tries again, and refused words get one more try at the end. `runtime.random_delay` makes the pauses between words less even.
- **Failing workers**: a worker whose words fail three times in a row is set aside for 5 minutes, and the others take its words. The run stops only when every connection fails.
- **Telegram reports** (Advanced page): a group gets a progress report every 15 minutes during a run started from the window. Make a bot with @BotFather, add it to the group, send a message there, paste the bot's token, then press **Find group** and **Save**. The token is kept in `.env`, so do not share that file.

## Database and recordings

Found words are saved in the database at `dictionary_cache.path`, so they are not looked up again. To fill it without making a deck, use **Database only** or:

```powershell
python main.py --database-only
```

The **Database** page shows, exports and tidies the saved words. Two exports are useful for Lexin: **Lexin base words (each once)** can be used as a new word list, and **Lexin in other languages** also saves those words in Persian or Ukrainian. **Recordings of words not found** deletes recordings that no card needs.

Each database keeps its recordings in its own folder, `Audio/<database file name>`, and inside the database file too, so copying the database file is enough.

If you used an older version, run these once:

| Command | When |
| --- | --- |
| `python main.py --split-audio` | Before 5.20: moves recordings from the shared `Audio` folder. Add `--dry-run` to only see what would move |
| `python main.py --pack-audio` | Puts the recordings in these folders into their databases |

## If something goes wrong

| Problem | What to do |
| --- | --- |
| Unsure about the settings | Run `python main.py --check` |
| The browser is missing | Press **Download** on the Setup page, choose Chrome or Edge there, or run `python main.py --setup` |
| A dictionary failed | The other results are still saved. See `Output/*_errors.json`, then run again |
| Words are missing from the deck | No dictionary had them; check the spelling. `output.skip_not_found = false` keeps them |

More: [troubleshooting](../TECHNICAL.md#troubleshooting).
