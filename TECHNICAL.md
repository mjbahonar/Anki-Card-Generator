# Technical guide

[Getting started](README.md) · [Tutorial](docs/guide.md) · [راهنمای فنی فارسی](docs/technical_fa.md)

Advanced configuration, source behavior, exercise rules, cache maintenance and development. For installation and your first deck, start with the README.

## Contents

- [Configuration](#configuration)
- [Settings GUI](#settings-gui)
- [Troubleshooting](#troubleshooting)
- [Exercise cards](#exercise-cards)
- [Lexin table pronunciation](#lexin-table-pronunciation)
- [Shared media destination](#shared-media-destination)
- [Dictionary cache and maintenance](#dictionary-cache-and-maintenance)
- [Development](#development)

## Configuration

| Section | Settings |
| --- | --- |
| `language` | Input language (`no` or `en`, etc.) and translation target (`fa`, etc.) |
| `input` | Excel file, sheet name/index, header, column name/index, duplicate removal, word limit and optional `first_row`/`last_row` range |
| `sources.*` | Enable/disable each dictionary; section order controls display order |
| `audio` | Enable audio, provider priority, US/UK accent, media directory, caching and optional copy to Anki media |
| `output` | Directory, filename prefix, selected formats and recovery autosave interval |
| `anki` | Deck name, deck ID and model ID |
| `style` | Card style: `Styles/cards.css` (Classic), `colours.css` (one colour per card type), `calm.css` (a book page), `pink.css`, `blue.css`, `ios.css` or `ubuntu.css` |
| `runtime` | Network timeout, translation retry policy, delay, headless browser and keep-awake |
| `info` | English footer text and link, or disable it |

Relative paths are resolved from the configuration file's directory, regardless of the working directory. Sheet/column indices start at **0**. A column name requires `header = true`.

`input.first_row` and `input.last_row` limit reading to Excel rows (the row numbers shown in Excel, header included); `0` means no limit on that side. They apply before `max_words` and before `order = "random"` shuffles. A reversed range is a configuration error, and a range that contains no words stops `--check` and the run with the last row that has a word. Rows outside the range are ignored, not reported as skipped.

The last row of every deck run is remembered in `Cache/input_marks.json` (`app/input_progress.py`), for workbooks and text files; the GUI's *Continue after the last word done* sets `first_row` to the first word below it. The row is found again by its word when rows were added or removed above it. A stopped run counts up to the last finished word (nothing in random order); Database only runs do not count. `input.mark_last_row = true` (optional, default `false`) also colours that row in an `.xlsx`/`.xlsm` workbook (`app/excel_mark.py`, colour `8CE0B4` or `8CE0B5`, whichever the row above does not have, so a row Excel coloured like its neighbour is not taken for a mark; the colour never goes on the cards). Only that row's cell formats and `styles.xml` change; the copy is read back and compared before it replaces the workbook. A workbook open in Excel is coloured the next time the button is pressed.

`runtime.source_timeout_seconds = 30` sets a shared time budget for each word/source, including retries, multiple entry pages and inflection waits. Each network operation uses the remaining budget; after it expires the source is skipped and processing continues. `0` disables this budget. `runtime.timeout_seconds = 30` separately limits an individual network operation and also applies to audio requests. Cleanup and local processing may add a little time beyond the network budget.

### Switching to English

In the same file, set `language.source = "en"`, select the desired input workbook, and enable sources such as `oxford`, `fastdic`, `cambridge`, `faraazin` or `b_amooz`. Headword audio follows `[audio.word]` for the input language (`en = ["fastdic", "google_tts"]` by default; `[]` disables it). Lexin is automatically skipped for English. To make a separate deck, set a different `deck_id` and `deck_name`; the shared `model_id` can stay the same.

For example, change the existing settings to these values:

```toml
[language]
source = "en"
translation_target = "fa"

[sources.fastdic]
enabled = true
examples_per_definition = 3

[sources.faraazin]
enabled = true

[sources.cambridge]
enabled = true
examples_per_definition = 3
```

Edit the existing sections rather than adding duplicate TOML sections. Dictionary sources are opt-in: changing the language does not automatically enable every compatible provider.

### Dictionary catalog

| Source | Supported input | Content |
| --- | --- | --- |
| `lexin` | Norwegian | Up to two exact Bokmål/Nynorsk headword entries: explanations, inflections, examples, idioms and compounds |
| `google_translate` | Configurable | Translation to `language.translation_target` |
| `dict_com` | Norwegian / English | Translations and phrases in the other language |
| `fastdic`, `faraazin`, `b_amooz` | English | Persian meanings |
| `dictionary_com`, `cambridge` | English | English definitions |
| `oxford` | English | Oxford Learner's main definitions and examples; no Oxford audio |
| `bokmalsordboka` | Norwegian | Bokmål articles and expanded inflection tables |
| `nynorskordboka` | Norwegian | Nynorsk articles and expanded inflection tables |
| `thesaurus` | English | Synonyms / antonyms |
| `google_dictionary` | English | Google's dictionary result |
| `images` | Configurable | Downloaded image results; `count` controls the limit |

Fastdic, Cambridge and Oxford keep their definitions and show up to `examples_per_definition` examples per definition (default: 3). Set it to 0 for definitions only. Site advertisements and navigation controls are excluded.

Sources incompatible with the selected language are skipped. Availability depends on the websites; markup changes or service restrictions are recorded as source warnings. Google Translate can return HTTP 429; retries are bounded and its failure does not stop other sources.

Oxford collects all available parts of speech for the exact headword. A page that only points to another word (*went*: past tense of *go*; *mice*: plural of *mouse*) shows that word's entry under a `went → go` line; a form without a page of its own (*children*, *happier*, *ice cream*) is found through Oxford's search, only when the found entry lists the form. Numbered entries with no definitions of their own (an idiom only) are skipped.

**Card styles.** `style.file` is the CSS that goes into the deck; choose it on the Appearance or Output & deck page. Classic is the base: `colours.css` and `calm.css` start with `@import "cards.css";`, the others with `@import "colours.css";`, and hold only their differences (`app/card_style.py` puts the named file's text there, because Anki cannot). For a style of your own, add a file to `Styles/` that starts with `/* Style: My name */` and that import. Exercise cards are wrapped in `<div class="kind kind-type">` (`sentence`, `gap`, `listen`, `reverse`) by the note type's template. To paste a style into Anki by hand, use its whole text in `Styles/For Anki`; after changing a style, `python main.py --export-styles` writes those files again. Anki keeps the style per note type, so importing a deck with another style changes older cards of the same note types too.

**Card design (Fastdic, Oxford, Cambridge).** `app/card_parts.py` builds these cards (Cambridge through `app/cambridge_card.py`, since 5.21): the headword with UK/US pronunciation and its other forms at the top, then the meanings grouped by part of speech, each group coloured (`.dict-v2 .pos-verb`, `.pos-noun`, `.pos-adjective`, `.pos-adverb`, `.pos-other` in `Styles/cards.css`, light and night mode), with grammar, CEFR level and subject tags and the examples under each meaning. Fastdic shows the Persian part-of-speech name and the Persian translation of each example (right-to-left); Oxford cards are English only, with numbered senses under their own headings and grammar patterns. Fastdic meanings also show its *formal* / *informal* tag and its short notes (`.dict-note`). After the meanings, Fastdic cards show **Word family** (`.dict-fam-row`), Fastdic's *English to English* part (*English meanings*: each meaning in English with up to 12 synonyms and the antonyms, `.dict-chip.dict-syn` / `.dict-ant`), its **Collocations**, **Phrasal verbs** and **Idioms** (English, then Persian), all read from the saved page (`sources.fastdic_extras`, order `card_parts.FASTDIC_PARTS`). Each part is a `<div class="dict-extra dict-part-<part>">`; these cards carry `dict-fd4`, and Fastdic cards without it are rebuilt from their pages the same way. Persian text in them is marked `dict-fa` (Persian meanings, part-of-speech names, subject labels, notes, example and phrase translations), and the forms' Persian labels are followed by their English names marked `dict-en-alt` (hidden by `Styles/cards.css`). `sources.fastdic.english_only = true` serves the card through `card_parts.english_only`: `dict-fa` removed, `dict-en-alt` shown, the English meanings moved up under the headword, meanings left with no example removed, the card marked `dict-en-only` (left-to-right, phrases as chips). `sources.fastdic.word_family`, `english`, `collocations`, `phrasal_verbs`, `idioms` (default true) and `english_only` (default false) only choose what cards and exports show: the saved result always keeps every part, `dictionary_content` removes the parts turned off when it serves the card (`card_parts.without_parts`, `sources.hidden_fastdic_parts`), and these options are not part of the cache key. Oxford cards end each entry with its **Idioms** (phrase, labels, meaning, an example) and **Phrasal verbs** (class `dict-ox2`, since 5.21). Cambridge cards (`dict-cam2`) show the headword with UK/US pronunciation, the main dictionary's parts of speech in their colours with Cambridge's guide words as `.dict-shcut` headings, numbered meanings with level, grammar, labels and examples (the pattern in `.dict-ex-cf`), idioms and phrases before their meaning (`.dict-cam-phrase`), then the idioms, phrasal verbs, synonyms and related words it lists as chips and the American and Business English meanings not already shown (up to 6 each), each a `dict-extra` part; a Cambridge result saved without its page is restyled from its own meanings. Cambridge pages are downloaded like Oxford's (`sources.cambridge_page`); the browser is used only when the download is refused or the page is not the usual one. Idiom, phrase and phrasal-verb pages (`be-on-uppers`, `yours-faithfully`, `shrug-off`) are cards with that phrase as the headword, a Cambridge error page is not saved, a collocation page (`abrasion-resistance`, `abscisic-acid`: words often used together, without a meaning of their own) is a card with the phrase as headword, Cambridge's short meaning of each word and the page's examples, a word Cambridge has only example sentences for (`abaxial`: "isn't in the Cambridge Dictionary yet") is a card with those examples and that note, a Cambridge page in a layout the program does not know fails at once (the browser would show the same page), and a word Cambridge sends to its start page is *not found*. Every such card carries the class `dict-v2`; a saved result without it is rebuilt from the pages saved in its `documents` the first time it is read, and stored that way (no lookup). A word Oxford does not have (spelling suggestions only, or no entry listing it) or Fastdic answers with HTTP 404/410 (Cambridge: its start page) is *not found*, so it is left out of the deck and saved as not found; connection errors still keep the word. Check and Run stop when every enabled dictionary is for another `language.source`.

**Word forms from saved words (Fastdic, Oxford).** Fastdic pages and Oxford entry headers list a word's other forms (verb forms, plural, comparative, superlative). Saved results index them in the `source_forms` table (results saved earlier are indexed on first use). When the dictionary cannot be reached (connection error, timeout, HTTP 429 or 5xx; not a 404), a form of a saved word is answered from that result (`ran → run`), for that run only and not saved; the log says *dictionary unreachable · built from saved forms, not saved*. With `sources.fastdic.offline_forms = true` or `sources.oxford.offline_forms = true` such forms are answered from saved words first, without asking the site, and saved. Cache keys are unchanged (`offline_forms` is not part of them). A single word with its own page that is also a form of other saved words gets their cards after its own (`absorbed → absorb`; `SourceContext.base_cards`, at most 2, added when shown and not stored). When a form is listed by two saved words and one of them is itself a form of the other (Fastdic's adjective page *absorbed* also lists *absorbs*), only the base word is used (`DictionaryCache._closest`). The Database page's *Word forms* counts Lexin's and these forms. Bokmålsordboka and Nynorskordboka include expanded inflection tables and preserve bold/italic emphasis. Nynorsk spelling may differ from Bokmål, so some input words may have no exact Nynorsk entry.

### Output and audio

Choose any subset of `xlsx`, `csv`, `apkg`, `html` and `json`. Files are named `<input workbook>_<filename_prefix>_<date-time>`. The HTML preview includes playable audio. JSON includes source errors; a separate `*_errors.json` is written when issues occur. Recovery CSV files save progress every `autosave_every` words; set it to `0` to disable. Ctrl+C saves partial results.

For example, `formats = ["apkg", "html"]` creates just an Anki package and a preview. The input filename, sheet and word column are independent of the chosen output formats.

A word written with a hyphen that a dictionary does not have is looked up again with a space and then without the hyphen (`address-bar` → `address bar`, `addressbar`; `sources.hyphen_variants`), in every dictionary but images and Google Translate; Oxford compares headwords without accents, spaces and punctuation, so the spellings of its own word list find their entries (`bid1` → bid, `blackberrytm` → BlackBerry™, `bird-s-nest-soup` → bird's nest soup, `blase` → blasé, `as-level` → AS (level)); words saved as "not in Oxford" before this rule (`oxford_scraper.MATCH_RULES`) are asked again. An Oxford page with only idioms or phrasal verbs (aback, allude) is a card with those parts.

Only the input headword's pronunciation is downloaded. `[audio.word]` chooses providers per `language.source` (`lexin`, `fastdic`, `oxford`, `cambridge`, `google_tts`; the first success wins, `[]` disables headword audio); `nb`/`nn` use the `no` list and unlisted languages use `audio.priority`. `cards.normal.audio = false` turns headword audio off for every language. Provider priority is independent of the visible dictionary list. Norwegian defaults to Lexin with Google TTS fallback; English defaults to Fastdic with a selected US/UK accent and Google TTS fallback. `oxford` and `cambridge` (English only, same `english_accent`, the other accent when the page has only that one) take the headword recording from the Oxford Learner's or Cambridge page: the page and MP3 already saved in the dictionary database when that dictionary is on, otherwise the page is fetched. Only a recording of the word itself is used (Oxford's verb-form rows count; a page of another word, children → child, does not), so the next provider says it otherwise. Files are named `oxford_us_en_…` / `cambridge_uk_en_…`. Oxford, Cambridge and Fastdic cards also get a ▶ next to each UK / US pronunciation (the same button as Lexin's inflection tables), in the deck and on the Dictionary page, when audio is on: the recordings are taken from the dictionary database's archive (Oxford, Cambridge) or downloaded once (Fastdic), saved under the headword recording's name in the database's audio folder and packed with the deck. Saved results keep the card without buttons; saved cards shown on the Dictionary page only use recordings already there. Cached audio is reused. Anki packages include only referenced media and the font, rather than the entire media directory. Lexin/Google audio is synthesized speech.

### Run report (PDF and PNG)

Add `"report"` to `output.formats` to get `<output>_report.pdf` and `<output>_report.png` after each run. The PDF has a summary page (status, workbook and row range, languages, deck, dictionaries, duration; words processed, found, indirect, not found, failed, with audio, from cache, skipped rows; a bar per dictionary), the full word list with each dictionary's result (✓ direct, ↪ indirect with its base word, ✕ not in the dictionary, ! failed, ⟲ from cache, ♪ audio), issues, and every setting of the run. The PNG is the summary page, for sharing. It is rendered with the Playwright Chromium already used for Lexin; a report failure is listed as an export failure and does not affect the other files.

### Anki identity

After the first import, keep the deck/model IDs fixed. Disabling or reordering sources does not change the schema. Note GUIDs depend on the model, deck, language and normalized word, so changing definitions or audio does not create a new note. Use a new deck ID when you want an independent deck.

To switch between several decks, list them under `[anki.saved_decks]` as `"Deck name" = deck_id`. Only `deck_name` and `deck_id` decide where cards go; the list is a convenience for switching (the GUI shows it as a deck picker with add and remove). Each saved deck needs its own ID. The list is optional, so older configs remain valid.

`anki.compact_decks = [2059400452]` (optional) lists the decks whose normal cards use the note type *Vocabulary Compact* (ID 1559328452) with the fields Word, Front, Back and Info, instead of *Unified Vocabulary V5* with a field for each dictionary. It is meant for decks to share: AnkiWeb and the editor then show no empty columns. Back holds the personal meaning and every enabled dictionary in order, so the card looks the same and switching dictionaries never changes the fields. Exercise cards have their own note types and are the same in both. In the GUI it is a switch for the active deck. Choose it before a deck's first import: note identities are the same in both structures, so Anki does not add a second note for a word it already has in the deck, but it does not turn existing notes into the other note type either.

```toml
[anki]
deck_name = "Norwegian Basics"
deck_id = 2059400454
model_id = 1559328451

[anki.saved_decks]
"Norwegian Basics" = 2059400454
"Norwegian Grammar" = 2059400455
```

## Settings GUI

`python main.py --gui` starts a small local server on `127.0.0.1` and opens the settings page in your browser. Options: `--port N` for a fixed port and `--no-browser` to only print the link. Press Ctrl+C in the terminal to close it.

- **One settings file.** The GUI reads and writes `config.toml` only. Edits replace values in place, so comments, spacing and key order are kept; dictionaries can be reordered, which changes their display order on cards. Before writing, the result is validated with the same rules as `main.py`. A missing workbook or style file is reported as a warning after saving.
- **Outside edits are safe.** If `config.toml` was changed in an editor after the page loaded, saving is refused until you reload.
- **Run, Check, Stop.** These start `main.py` as a separate process, exactly like the command line, so every run reads `config.toml` from disk. Unsaved changes are saved first. **Stop** finishes the current step (usually a few seconds), saves finished words as a `_partial` file and exits; it uses a stop file, not a console signal, so the browser is never cut off mid-call. Pressing Stop a second time ends the process immediately (nothing more is saved). In a terminal, Ctrl+C behaves the same: the first press stops after the current step, a second press stops at once.
- **Workbook and style files**: type a path or use **Browse…** (the Windows file dialog on this computer). The refresh button rescans the folder and checks that the file exists.
- **Decks** (Output & deck page): pick the active deck from `[anki.saved_decks]`, add a new deck (the next free ID is suggested) or remove one from the list. Removing it from the list does not change Anki.
- **Cache maintenance** (Advanced page) runs `--clear-source-cache` for one dictionary.
- **Skip word** (shown during a run): leaves the current word out and continues with the next. It uses a skip file like Stop; the word's dictionary lookups notice it at their next step (through the time budget), so a slow Lexin page is left within a moment, and nothing of that word is saved or cached. A press that arrives after the word finished is ignored.
- **Dictionary** page: type a word and get every enabled dictionary's result, like a dictionary website. It uses `app.api.Lookup`, so saved results come first and new results are saved exactly as in a run. When Lexin cannot be reached, the saved entries answer (the word's own entries and the words it is a form of); when nothing is found, saved words that differ only in å/æ/ø are suggested. Results are shown in a shadow DOM (scripts and event attributes removed, the card CSS applied), and their sounds and images load from `GET /media/<name>`: a plain file name with a sound or image extension, looked up in the audio folder and `Output/media`. The headword pronunciation is the one a card gets (`Lookup.word(..., audio=True)`); table sounds of offline answers are restored from the saved entries.
- **Search inside entries** (Dictionary page, since 5.21): the same box also searches everything saved, in every database of the database folder (the open one first, then the others such as `Template.sqlite3`; `*.before-*` backups are left out). A Norwegian or English word finds the compounds, idioms and examples that contain it (*bokorm* in the entry *bok*); a phrase finds its words together, also in other forms (*komme igjen* finds *kom igjen!* in *komme*); Persian (or Ukrainian) text finds the words whose meaning has it (*کتاب* → *book*), and is searched only in the saved data, without a lookup. Hits are grouped as *Headwords containing it*, *Words whose main meaning has it* (the first meaning of each part of speech), *Words whose other meanings have it*, *Compounds and idioms with it* and *Examples with it* (folded), 3 per group with **Show more**. In each group the rows closest to the search come first: the exact words, then other forms, words beginning with them and the words apart; then a text that is only those words (*روزنامه*: *avis*, *newspaper*), then one that has them as an item of a list, at its start, or elsewhere; then shorter texts. A row opens the saved card, scrolled to the line the hit came from (highlighted, the found words marked), with its sounds from that database's audio folder (`GET /media/<name>?db=<database name>`); **Back to the results** shows the list as it was (open groups, **Show more**, scroll position) with the opened row marked. When the word itself is found, the card is shown as before with a folded **Also appears in N other places** strip. The hits follow the dictionary picker (all dictionaries, Lexin in every language, or one dictionary or Lexin language; `GET /api/search?dict=`), and the chips under the search box choose the databases (`dbs=`, remembered in the browser; at least one). The word's card and the picker follow the chips too: `POST /api/dictionary/choices {databases}` lists each dictionary saved in them (`search_index.dictionaries`: Lexin once per translation language) as `saved`, and the online ones for the source language as `online`; `POST /api/dictionary {word, dictionary, databases}` looks the word up online only when the open database is chosen, then adds each chosen database's saved cards for the dictionaries not covered (`search_index.saved_cards`: the result whose headword is the word, else the results that list it as a form, and Lexin's offline answer per language), each section with its `db` and the headword sound with `audio_db`. One card per dictionary (each Lexin language apart): the one looked up just now, else the newest saved in a chosen database. Cards are shown in today's design (`search_index.restyled`, not saved in a database that is not open). When no result names a recording, the headword's is looked for in the chosen databases' audio folders by its file name (`search_index.find_sound`: `audio_filename` with Lexin, Fastdic and Google providers), also for a hit's card. Other databases are only read. A long answer gets a contents list on its left (wide windows): the word, each dictionary and its card's parts (`.dict-group` parts of speech, `.dict-extra` parts, Lexin entries). While a word is looked up, **Look up** becomes **Stop** (`POST /api/dictionary/stop`): the page is free at once and the lookup ends at its next step, like Skip in a run (what was saved stays saved), so a Lexin that cannot be reached no longer blocks the page. The search uses an index the GUI builds once in each database in the background (`GET /api/search/status`); see [Full-text search index](#full-text-search-index).
- **Settings file** (Advanced page): **Export settings** downloads `config.toml` as it is (comments included); **Import settings…** checks the chosen file with the same rules as Save, keeps the current file as `config.backup-<date-time>.toml` and then uses the imported one, merged with what belongs to this computer (`tools.merge_imported_settings`, since 5.21.1): saved decks the file lacks are added to `[anki.saved_decks]` (by deck ID, the active deck too; a clashing name gets " (2)"), `input.file`, `dictionary_cache.path` and `media.anki_directory` stay when the file's path does not exist here, `runtime.worker_proxies` stays when the file has none, and `anki.model_id` / `practice.model_id_base` always stay. The message after Import lists what was kept.
- **Themes** (bottom of the side bar, or Appearance page → *This window*): **Calm** (the default: flat, low contrast, the run log as a narrow column at the side that opens with **Log**, by itself for Check and when something fails, and is otherwise left as you last had it, sections that fold with a click on their title, navigation at the bottom in a narrow window), **Classic** (the earlier look) and **macOS** (Calm's layout with the look of a Mac, after the Dictionary app's macOS theme: a colourful wallpaper, sections as windows with the three buttons, coloured icons), each light, dark or like Windows. The choice, with the interface language and whether the log is open, is kept in `Cache/gui.json` (not in `config.toml`), so the next start looks the same in any browser. `static/theme.js` sets `data-theme` and `data-mode` on `<html>` before the page is drawn; `static/app.css` is the classic theme and the base, `static/rail.css` is the layout Calm and macOS share (`data-layout="rail"`), `static/calm.css` and `static/mac.css` only their colours and shapes. Cards and `Styles/cards.css` are not affected.
- **Find a setting** (top of every page, Ctrl+K): searches names, sections, help texts and `config.toml` keys (`findSettings` in `static/app.js`); Enter opens the page and marks the setting.
- **Input template** (Input page): downloads `Template.xlsx`, or a workbook with the same five columns when the file is missing.
- **Database file** (Database page): **Open another…** uses an existing database of this program; **Create new…** makes an empty one (for example for English). Both change `dictionary_cache.path`; the old file is not touched.
- **Export word list** (Database page): the current search, all saved words, only words found directly, Lexin base words (each base word once, with the variants and Lexin languages it is saved in), or the form index (form, base word, variant), as XLSX or CSV (UTF-8 with BOM for Excel). Word is the first column, so a list can be used as input.
- **Security.** The server listens on localhost only. API requests need a random per-session token from the printed link, and requests from other hosts or web origins are refused.
- **Languages.** English and Persian (فارسی). Pick the language at the bottom of the side bar; the choice is remembered. Persian is right-to-left and uses the Vazirmatn font from `fonts/` (OFL); paths, codes and IDs stay left-to-right. English text is in `app/gui/i18n.py`, Persian in `app/gui/strings_fa.py`; to add a language, add a module like `strings_fa.py` and register it at the end of `i18n.py`. Missing keys fall back to English. Messages from `main.py` (log, validation errors) stay English.

`main.py` checks `requirements.txt` before its other imports (`app/first_run.py`, standard library only) and installs with pip only the packages this Python lacks, never the whole list, so versions other programs use stay. `python main.py --setup` (or `--setup packages` / `--setup browser`) does the downloads without the window. When `runtime.browser` is empty and Playwright's Chromium is missing, `--gui` starts its download and opens the Setup page; Stop ends it. `add-shortcut.ps1 -Folder <folder> -Python <python.exe>` makes one shortcut, as the page's switches do.

The GUI needs `tomlkit` (included in `requirements.txt`). It does not change `app.api`, the card output or the Anki schema.

## Troubleshooting

Images use `sources.images.priority = ["google", "commons"]`: try Google first, then Wikimedia Commons when Google is unavailable or fewer images were downloaded. Set `enabled = true` and `count = 3` to enable images; `["commons"]` skips Google. `"bing"` adds Bing Images (full-size pictures from the websites Bing finds for "<word> clipart", with strict SafeSearch; the card credits the site). Bing images carry no license information and automated searching is outside Bing's terms, so use them only for personal study material and expect Bing to block it some day. Google currently answers automated searches with a CAPTCHA on many networks. Images are stored locally and bundled into Anki, with Commons attribution/license text. Results are automatic and may need review for ambiguous words.

Dict.com currently uses the English–Norwegian pair: English input returns Norwegian meanings, not Persian. Disable it for an English–Persian deck; use Fastdic for Persian meanings and Cambridge for English definitions.

Each word shows `OK`, `EMPTY` or `FAIL` for each source, its elapsed time and audio status. The final console report lists per-source totals, words saved, audio coverage, issues and output paths. Failed sources remain empty and are hidden on cards; available sources are still exported. Detailed errors are saved in `*_errors.json`. Interrupted or unexpectedly stopped runs save available rows with a `_partial` suffix. Export/report failures return exit code 1; interruption returns 2; completed runs (including source warnings) return 0.

| Symptom | What to check |
| --- | --- |
| A dictionary is missing | Its `enabled` setting, language compatibility and the run's `*_errors.json` report |
| Google translation is empty | HTTP 429 or another source error; wait before retrying or disable this source |
| Browser unavailable | Press Download on the Setup page or run `python main.py --setup browser`; or set `runtime.browser` to `chrome`, `msedge` or a browser's path |
| Wrong words or input error | `input.file`, `sheet`, `header` and `word_column`; run `python main.py --check` |
| A source stops returning content | The site's availability or changed markup; other sources can still complete |

Lexin supports `variant = "bokmal"`, `"nynorsk"` or `"both"` in `[sources.lexin]`. With no variant, `nn` input uses Nynorsk and other Norwegian input uses Bokmål. Both entries share the existing Lexin field, preserving the Anki schema and note identity. Audio follows the input variety (or Nynorsk when explicitly selected).

## Exercise cards

Excel may contain five adjacent columns starting at `input.word_column`: **input | type | tags | answer | meaning**. Existing one-column and four-column workbooks continue to work; blank type means `normal`. Type names are case-insensitive. Comma-separated input tags are merged with the automatic type tag; whitespace within a tag becomes an underscore. Each `[cards.<type>]` section allows editing `title`, `instruction`, `tag`, and `audio`. Leave the normal title/instruction blank to retain the vocabulary front.

The fifth column is an optional personal meaning for every card type. Non-empty text appears first in the answer section, under the heading `meaning.title` (default `meaning`, empty for none), before dictionary results or exercise answers; English Info stays last. Direct Excel text formatting, including rich-text bold/color and line breaks, is retained. Blank/missing meaning creates no section. It does not replace the Answer column or affect typing comparison, speech, dictionary caching or note identity. Existing Anki fields/model IDs are retained; rerun and import the APKG to update cards.

Set `[meaning] enabled = false` in config.toml to hide personal meanings for every card type; `true` enables them (also the default for older configs). The Excel text remains intact. Regenerate and import the APKG after changing this option.

Set `[meaning] html = true` to read Meaning cells as HTML, for example `<table><tr><td>et hus</td><td>huset</td></tr></table>`, `<a href="https://...">link</a>`, `<br>` or `<span style="color: red">`. Excel cell formatting is then ignored; use `<br>` for line breaks. Scripts, event handlers, iframes, forms, non-http(s) links and styles that load resources are removed. Images must be plain filenames already in Anki's media folder. `false` (default) shows tags as typed text.

Excel font names include the bundled Vazirmatn fallback for devices without Windows fonts such as Calibri. A real Vazirmatn 700 bold face is included alongside the original regular font and packaged in APKG. This improves bold rendering on Android without depending on synthesized font weight. The open-source font and license come from [Vazirmatn's official repository](https://github.com/rastikerdar/vazirmatn). Import/sync the regenerated package and its media. Phone card zoom, OS text scaling and WebView fonts can still affect sizing and line wraps; desktop browser mobile emulation does not prove identical rendering on a physical phone.

| Type | Input | Answer column | Audio |
| --- | --- | --- | --- |
| `normal` or blank | Dictionary headword | Optional, unused | Existing vocabulary pronunciation; default Lexin then gTTS |
| `type` | Meaning/prompt, e.g. house | Required: hus | Answer on back; native Anki typing comparison |
| `sentence` | Prompt sentence | Required: sample translation | Sample answer on back; self-assessed speaking |
| `gap` | Sentence containing `[…]` or `[...]` | Required: missing text | Completed sentence on back; recall then reveal |
| `listen` | Sentence in the practised language | Optional: translation in question language | Front audio, hidden text; text and repeat audio on back |
| `reverse` | The meaning, e.g. to read | Required: the word itself, e.g. lese, or several: rask; fort (one line) | The word's pronunciation on the back, as on a normal card |
| `direct` | Only the word, e.g. første | Empty | The word's pronunciation on the back |
| `direct` | The meaning, e.g. know | Optional: its words, e.g. å vite; å kjenne (one line) | Each word's pronunciation on the back |

A `reverse` card is looked up like a normal card, with the word in Answer: the back shows that word, its pronunciation, the personal meaning if there is one, and its dictionary cards. The answer language is `language.source`; the question language is the other language of `[practice]`. Its title, instruction, tag and audio are in `[cards.reverse]`. Unlike the other exercises, its identity includes the answer, so *to read* → *lese* and *to read* → *lese opp* are two cards.

Several words with `;` (or `؛`) between them make one card: the front says how many, the back lists them all with their recordings, then each one's dictionary cards. Each is looked up, skipped and reported like a word of its own, and one that no dictionary has is left off the card. The identity goes by the first word, so words can be added after it later without making a new card; a second row with the same meaning and first word counts as a duplicate.

A `direct` card (*Direct reverse* on the Cards page) needs only the word: with a blank Answer, a word of `language.source` is looked up like a normal one, the main meanings of its entries (from the first enabled dictionary that gives one, else the Meaning column) become the front, and the back is that of a `reverse` card: the word, its recording and its whole dictionary cards. Such a card uses the reverse note type, title, instruction and audio setting, but the tag of `[cards.direct]`, and its identity goes by the word alone. A blank-Answer row counts as a meaning instead when it is in Persian, or when it is no headword or form in the saved Lexin entries but the main meaning of one; *fast*, which is both, is the Norwegian word.

With a meaning in Word, a `direct` card has it on the front and only its words on the back, one line each with its recording (in the order of `audio.word`), without dictionary cards. With a blank Answer the words come from the Lexin entries saved in the database, never from a website: up to four Bokmål words that have this as (an item of) their main meaning, the more common ones first, with *å* or their article. *to* in front of the meaning asks for verbs, *a*/*an*/*the* for nouns, and *buy / purchase* is two meanings. A meaning in Persian is searched in the Persian entries. The log shows the words; when there are none, the card is left out and reported. Rows with the same meaning are one card with all their answers. The identity goes by the meaning alone, so the answers can change later. Settings: `[cards.direct]`.

**Text files.** `input.file` can be a `.txt` file: one word per line, every line a `normal` card. `sheet`, `header` and `word_column` are ignored, empty lines are passed over, and `first_row`/`last_row` are line numbers. UTF-8 (with or without BOM), UTF-16 with BOM and Windows-1252 are read.

Unknown types, missing required answers, and gaps without the marker are skipped with Excel row numbers and a saved error report. Listening cards with disabled/failed audio are skipped. Blank optional columns never invalidate a normal card. Duplicate checking includes exercise type and language pair; answer edits keep exercise identity stable. First duplicate wins. Change the question/type/language pair to create a different exercise.

`[practice]` sets `question_language` and `answer_language`, independently of dictionary `language.source`/`translation_target`. Codes such as EN/NO/FA are accepted. Instructions remain English; `{question_language}` and `{answer_language}` insert display names. Optional `[practice.language_names]` overrides names for other codes. Changing languages does not translate Excel content. Persian/Arabic/Hebrew/Urdu exercise text and the typing input use RTL, while English headings stay LTR.

Exercise audio uses gTTS directly, with a language/text-specific cache and global plus per-type audio switches. For `nb`/`nn`, gTTS uses generic Norwegian `no`; there is no dedicated Nynorsk voice. Anki's review preferences control automatic playback. No microphone recording, speech recognition, translation generation, or automatic speaking grading is performed.

**Anki compatibility:** the original V5 vocabulary model, fields, GUIDs and source ordering behavior are retained. Six separate additive models (`Vocabulary Exercise · type/sentence/gap/listen/reverse/direct`) use IDs starting at `practice.model_id_base`; keep this base fixed after import. There is no migration of existing vocabulary notes and no existing model schema is replaced. All seven types go in the same deck. New models are included when that type is present in APKG.

The regular CSV/XLSX remain analysis exports. Every CSV export also writes `*_anki.csv`, with note-type/HTML/tag/GUID import headers and positional fields. Import the APKG first to install the matching exercise models; then import this companion CSV in Anki Desktop (2.1.54+) to update notes. Select the intended deck. Keep the GUID and identity fields unchanged to update the same notes as APKG. CSV does not carry templates, CSS or media; audio must be available in `collection.media` (APKG includes referenced media). Use APKG for the easiest complete import. HTML preview includes fronts and revealed answers; it is not a quiz.

`anki.tags` holds tags for every card of the deck, next to the card type's `tag` and the row's own Tag cell; tags do not change a note's identity. `python main.py --check` prints what a run would do without looking anything up: words, input, languages, dictionaries (and enabled ones that do not fit the language), the order recordings are tried in, deck, tags, outputs and database. A run starts with the same summary (`app/run_summary.py`).

`anki.show_tags = true` (optional, default `false`) shows each card's tags at the bottom of its back, above Info, without the card type's own tag. They are written in the Info field, so no field, template or note identity changes; tags edited later in Anki do not change the line.

`anki.subdecks = true` (optional, default `false`) puts each card in a subdeck of `deck_name`: the first tag in its row's Tag cell, else the first tag of `anki.tags`; the card type's own tag is never used. `::` nests (`Norsk::Kapittel3`), and a card without such a tag stays in the deck itself. `anki.subdeck_tags` limits this to some tags, with commas between them: the first of the card's tags that is listed counts, `*` stands for any text (`Kapittel*`), upper and lower case are the same, and a listed tag includes the ones nested in it; empty means every tag. Subdeck IDs are derived from `deck_id` and the name, and note identities do not depend on the subdeck, so switching it on or off makes no duplicates. Anki does not move cards it already has when a deck is imported: to move them, search `tag:Kapittel3` in Browse and use Cards > Change Deck. The `_anki.csv` file gets a deck column while this is on.

Validation: `python -m unittest discover -s tests -v` and `python main.py --check`.

**Parallel lookups.** `runtime.parallel_lookups` (1-5) starts helper workers, each with its own browser and HTTP session, that look the next words (up to `runtime.lookahead` ahead, 200 by default, 1-5000, read again during a run) up and save them in the dictionary database; the run itself stays one word at a time, in Excel order, and finds them saved, so the report, Skip, Stop and autosave behave as before. While the run waits for a word a helper is busy with, it looks the next free word up itself (`Prefetcher.help_once`); a helper's failures are not reported, since the run looks that word up again. Without the dictionary cache the run falls back to one worker. **Lexin in other languages** shares its word list between the workers. `runtime.worker_proxies` gives each worker (in order; worker 1 is the run) a proxy: `""` for direct, `http://`, `https://` or `socks5://host:port` (sent to Chromium and to `requests`, with remote DNS for socks5). Each worker's **Test** button opens the home pages of up to three dictionaries that are on for the input language through its connection (`tools.test_proxy`, `tools.active_sites`) and shows the time or the error (*HTTP 429 (too many requests)*) per site. The GUI sets the worker count during a job through a control file (`ANKI_CARD_GENERATOR_WORKERS_FILE`), read before each word. During a run `/api/save` accepts only `runtime.parallel_lookups` and `runtime.worker_proxies` (`server.workers_only`); the count also goes to the control file, and every worker reads the proxies again before each word (`parallel.LiveProxies`, re-read when config.toml changes) and switches with `parallel.switch_proxy` (downloads at once, the browser restarted on its next use). A worker that is turned off closes its browser and HTTP session; turned on again, a new one starts. Each result in the log names its origin: looked up now (by worker 1 and its connection when there are several workers), looked up just now by a helper (`Prefetcher.helper_of`), saved before this run, or built from saved entries. Helpers also download each word's headword recording (`prefetch` in `main.run`, for words a dictionary found), so the run finds it in the Audio folder and does not pause; the Fastdic recording is read from the page the dictionary just used (`SourceContext.remember_page`, `fastdic_pages`) instead of a second request. **HTTP 429.** `SourceContext.fetch` waits `runtime.rate_limit_wait_minutes` × 2^(try-1) (`sources.rate_limit_seconds`; v5.19.0's `rate_limit_wait_seconds` is still read; or a longer *Retry-After*; each wait at most 30 minutes) and asks again, up to `runtime.rate_limit_retries` times; the wait extends the source deadline, checks `skip_check` / `stop_check` (the run's Skip and Stop) and `stop_event` (a helper's `Prefetcher.stopping`, Lexin's halt). A word whose dictionary still failed keeps its row; its last log line names the missing dictionaries, and its failed lookups (429, dropped connections ...) are collected in `retry_later` and tried once more by `main.retry_refused` after the last word, before export (success updates the row, the report counts and removes those errors). Failures are never cached, so the next run asks again. The run pauses `parallel.word_pause(config)` = `word_delay_seconds` (+ `random.uniform(0, 1)` when `runtime.random_delay` is on) only after a word for which a site was asked or a recording downloaded (`SourceContext.audio_downloads`); helpers likewise. Words left out of the deck get no recording. The Database page's **Recordings of words not found** (`tools.not_found_recordings`, `/api/db/not_found_audio`) lists the `google_tts_*` / `fastdic_*` recordings of words with no result content in any dictionary that no saved result or entry refers to, and deletes them on request.

**Database only** (`python main.py --database-only`, or the GUI button next to Run) runs exactly like a normal run (same sources, cache, audio, forms, Stop and Skip) but writes no deck and no `output.formats` files and makes no autosaves: only `<stem>_database_report.pdf/.png` (always, even without `report` in formats) and `<stem>_database_errors.json` when there are issues. Exercise rows are skipped, since they are not looked up.

Set `input.order = "excel"` (default) to preserve worksheet order, or `"random"` to shuffle complete records on each run before fetching/exporting. The workbook is unchanged and answers/tags stay with their questions. `max_words` selects the first valid records before shuffling. This controls generation order; Anki review order is configured separately in Anki.

Multi-blank `gap` exercises stay on one card. Put each answer on its own line in the Answer cell, in blank order (Excel: Alt+Enter). Both […] and [...] markers can be mixed. Counts must match and answer lines must not be empty; otherwise the row is skipped with a report. The back shows the complete text with highlighted answers and preserved line breaks. Audio reads the completed text. Grade the entire exercise yourself. Commas are literal answer text, not separators.

Gap fronts now have one editable input per blank (including Preview); grading remains manual for the entire exercise. The native `type` comparison input appears during actual Anki review, not in Anki’s Preview dialog. Re-run and import the new APKG to update existing templates/content.

**AnkiDroid keyboard:** If tapping a gap input focuses it but does not open the keyboard, enable **Settings → Advanced → Workarounds → Type answer into the card**, then leave and reopen the review screen. This setting resolved the issue on a tested Android device. The option's location/name may vary by AnkiDroid version. See the [AnkiDroid manual](https://docs.ankidroid.org/#_workarounds).

## Lexin table pronunciation

`[sources.lexin] entries = 2` checks the first N Lexin results (1–10) and keeps those whose headword exactly matches the input, so homographs such as reise show both meanings. Older single-entry caches are reused only with `entries = 1`.

Set `[sources.lexin] table_audio = true` to include pronunciation controls only for inflection-table forms in the exact Lexin entry. The global audio switch also applies. Files are cached and bundled; table controls do not autoplay. Set it to false for text-only tables. Additional network work shares the source time budget; increase it for large tables. Example/idiom pronunciation is excluded.

Lexin table pronunciation prefers the original Lexin audio, with a short per-control wait and gTTS fallback if it is unavailable. These controls never play all forms automatically. The `type` template uses only one native comparison, inherited on the back through FrontSide.

Table pronunciation checks both original Lexin files and previously downloaded gTTS fallback files before making requests. For uncached forms, Lexin gets up to 1.5 seconds when fallback is available; after a failed attempt, the remaining uncached forms of the same word use fallback without repeating the service wait. Cached original Lexin files remain preferred. Replay-button icons are omitted from media archiving; dictionary illustrations are retained. This reduces fresh-fetch delays without invalidating existing dictionary caches.

For isolated live timing diagnostics, run `python -m tests.benchmark_lexin --label measurement hus hund bil`. It uses a temporary dictionary database and copies of existing audio under Output, measures fresh dictionary fetches and repeat cache hits, then writes `Output/lexin_benchmark_measurement.json`. User workbooks, the real cache and original media are not modified. Fresh timings vary with the network and audio-service response.

Lexin table audio uses compact replay buttons rather than media-player bars, with no autoplay. Gap questions and completed answers align to the text direction (LTR left, RTL right); speaking answers omit the sample-answer notice.

## Shared media destination

Shared media destination: set `[media] anki_directory = "C:/.../collection.media"` once near the top of config.toml. Audio and images keep their local originals and are copied there, including cached audio and table pronunciation. Database-only runs (`--database-only`, which make no deck) and parallel helper workers copy nothing there. Blank disables external copying. Legacy audio.copy_to remains supported when the media section is absent. Use forward slashes in double-quoted TOML paths, or single quotes for literal Windows backslashes.

Native typing accepts one answer line; multiline type answers are skipped with a reason. Typing direction is note-specific so importing another practice language does not change older cards. The exercise audio status and failures are shown in the console.

## Dictionary cache and maintenance

`[dictionary_cache]` in `config.toml` enables a local SQLite database at `Cache/dictionaries.sqlite3`. Successful results are reused across runs by normalized word, dictionary and effective source options. Fixed dictionaries such as Oxford do not depend on the selected input language; Lexin variants remain separate. Translation results also include the source/target language pair. Changing examples, image count or audio options uses a separate result. Anki fields and note identities are unchanged.

The database stores the exact generated card HTML, original fetched entry HTML and byte-for-byte backups of downloaded media. Original image-search files are retained alongside the resized card copies. Original entry images and directly exposed MP3 URLs (including Oxford pronunciation) are archived inside the database (`result_media` kind `archive`, read with `DictionaryCache.archived`), even when the card renderer omits them. They are no longer written to `Cache/media` or unpacked there: headword recordings and play buttons read them from the database, so a `Cache/media` folder left by an older version can be deleted. Dynamically generated Lexin headword/table audio is saved when enabled; site controls requiring other interactions are not automatically executed. This archives received entries, not an entire dictionary website. Archived-only assets do not change card appearance or audio priority.

Audio used by cards stays in the open database's folder, `[audio].directory/<database file name>` (`Config.audio_dir`, `app_config.database_audio_dir`; for example `Audio/dictionaries-English` for `Cache/dictionaries-English.sqlite3`), so each database and its recordings move together. Every recording a run uses is also kept inside the database (`sound_files`: file name → `assets` digest, the same bytes stored once; `DictionaryCache.store_sound`, `stored_sound`, `has_sound`), so the database file alone holds them: a file missing from the folder is written back from the database when a run needs it (`SourceContext.restore_audio`, play buttons, `cached_exercise_audio`), and the GUI serves and finds recordings kept only there. `python main.py --pack-audio` keeps the recordings already in each database's folder inside that database (`DictionaryCache.pack_sounds`; the folder is left as it is, and may then be deleted or not copied along). `python main.py --split-audio [--dry-run]` (`app.audio_split`) moves recordings from a folder shared before 5.20 by the file names each database stores (`results.sound`, `result_media`, `entry_media`, entry HTML), then by the language in the file name, never overwriting; card images stay in `[output].directory/media` (currently `Output/media`). Cache hits restore missing or changed files from database backups and register card media for APKG and optional copying to `[media].anki_directory`. Existing downloaded audio is reused; older text/image results are populated on their first successful run after this update. Failed, timed-out or incomplete results are retried rather than cached. A word that a dictionary *definitely* does not have is remembered (see below); other empty results are retried. Cache errors produce warnings and allow fetching to continue.

Set `dictionary_cache.refresh = true` to fetch again and replace successful results; then return it to `false` for reuse. `enabled = false` disables dictionary caching. Paths are relative to `config.toml`. The cache is local and ignored by Git; back up the SQLite file to preserve entries and media together. No extra database dependency or server is needed.

SVG entry images are also archived without conversion. Failure to archive an optional original-entry image/audio file does not prevent caching valid card content and its downloaded media. The failed asset URL and error are recorded in the original document metadata; use `refresh = true` to retry these optional assets. This differs from incomplete dictionary text or card pronunciation, which still prevents caching the incomplete result.

To inspect the database visually, install [DB Browser for SQLite](https://sqlitebrowser.org/dl/), open `Cache/dictionaries.sqlite3`, and select **Browse Data → results**. Columns include `word`, `source`, `content` (card HTML), `sound`, `documents` (original entry metadata/HTML) and `saved_at`. `result_media` maps results to filenames, and `assets` contains the binary file backups. In **Execute SQL**, use this read-only listing:

```sql
SELECT word, source, saved_at, sound FROM results ORDER BY source, word;
```

### Words a dictionary does not have

When Lexin answers and the word is not in it — the page says *Ingen treff*, or none of the inspected results is an exact headword match — the cache stores a "not found" result (empty content) and later runs skip the lookup instead of waiting for the browser again. The run shows `EMPTY` followed by `CACHE not in lexin (saved earlier)`. It never expires. Timeouts, network or browser errors are never saved as "not found"; with `variant = "both"`, both variants must answer "not found". Changing Lexin settings (for example `entries` or `variant`) gives a separate cache entry, so the word is checked again.

To check a word again: `python main.py --refresh-word WORD [--source SOURCE]` looks it up now with the enabled dictionaries and replaces its cached results (a dictionary that cannot be reached keeps the saved one); `--clear-cache WORD` only deletes; `refresh = true` rechecks everything; the GUI's **Database** page can forget all "not found" results of a dictionary.

### Database page in the GUI

The **Database** page of `python main.py --gui` shows the cache file size, number of words and results, indirect results (found through an inflected form, shown as `Indirect → gå`), "not found" results, stored media and text per dictionary, and the recordings in the open database's audio folder (`tools.audio_folder`: number and size per provider, from the file names; recordings are files, not database rows). Search words (with dictionary and found/not-found filters), open a result to see its saved card content, settings and media, **Fetch again** (runs `--refresh-word` for that dictionary) or **Delete** it. Select results with the checkboxes and **Delete selected**, or **Delete all matching** to remove everything the current search and filters match (also rows not loaded yet). Maintenance: **Compact file** (removes icons, scripts, styles, the site's search, FAQ, citation and nearby-word boxes, Fastdic's ads and meaning pictures from the pages saved with Fastdic, Oxford and other dictionary results, deletes the stored pictures no page refers to any more, then `VACUUM`; cards and word forms are unchanged, and new pages are saved slim already), **Recheck all not found** or per dictionary, and **Clear cache** for a whole dictionary. Changes that write to the database wait while a run is in progress. Deleting a result keeps the audio and image files in your folders.

### Full-text search index

The Dictionary page's search inside entries (`app/search_index.py`) uses an SQLite FTS5 index kept in each database, in new tables only: `search_docs` (the indexed rows: a headword with its main meaning, a meaning, a compound or idiom, or an example, each with its translation), `search_refs` (one row per indexed result or Lexin entry), `search_queue` and `search_info`. Triggers on `results` and `entries` put every saved, changed or deleted result in `search_queue`, so even a program version without the index leaves nothing out. `results`, `entries` and the other tables are never changed; the cards, fields and note identities do not depend on the index.

- **Built once per database.** When the GUI is open and no run is going, it copies each database that has no index yet to `<name>.before-search-index.sqlite3` (SQLite's backup, after checking the free disk space) and then indexes it in batches of 100 in the background; during a run it does not start a new database and goes on in batches of 10. Or run `python main.py --build-search-index` (all databases of the folder, with the backup and progress). A 1.2 GB Lexin database takes about 5 minutes, a 78,000-word Fastdic database about 8 minutes; the page searches what is indexed so far and says which databases are still being indexed.
- **New results.** A lookup (run, Dictionary page, Lexin in other languages) indexes what it just saved; anything else in the queue (deleted results, saves by an older version) is indexed by the GUI.
- **Index versions.** `search_info.version` holds the index rules (`INDEX_VERSION`). An index from an earlier version is brought up to date by queueing only what it indexed differently (`UPGRADES`: version 1 → 2 re-indexes Cambridge and Oxford results, whose cards gained idioms, phrases and other dictionaries' meanings in 5.21.0); an unknown version is indexed again in full. The GUI does this when no run is going, and `--build-search-index` too. Cards are indexed in today's design (`restyled`), read as Cambridge/Oxford phrases (`.dict-cam-phrase`), parts after the meanings (`.dict-extra`) and their listed idioms and phrasal verbs.
- **What is indexed.** Lexin entries: the headword with its translation, explanations (*forklaring*), compounds (*sammensetning*) and idioms (*uttrykk*), examples (*eksempel*), each Norwegian line with the translation after it; word class and grammar are not. Cards in the dictionary design (Fastdic, Oxford): the headword with the first meaning of each part of speech, the other meanings, English meanings with synonyms, collocations, phrasal verbs and idioms, examples with their Persian; older designs their definitions and examples. Persian is matched with one spelling of ی and ک, without short-vowel marks, and with the half-space as a space.
- **Order.** The exact word or phrase first, then the phrase with other forms of its words (from `entry_forms` and `source_forms`), then words beginning with it (*bok* → *bokorm*, single words of 3 letters or more), then all its words anywhere in one row. The same row in two databases (a copy) is shown once.
- **Removing it.** `search_index.drop(db)` removes the four tables and their triggers; the backup copy can be deleted once the index works.

### Words written with å, en, ei, et, "!" or "."

For Norwegian input, a leading `å`, `en`, `ei` or `et` and a final `!` or `.` are removed before any dictionary lookup (abbreviations such as `f.eks.` keep their dots, and a particle typed alone, such as `en`, is looked up as itself); Lexin would otherwise search the whole phrase and return unrelated words. They never filter meanings: `en skål` shows both *skål* entries (the bowl and the toast), so a card never hides that a word is also a noun or a verb. `å lese` and `lese` therefore share one cached result. One exception: after `å`, an a-infinitive also gets the verb's e-infinitive (`å kjøpa` shows the noun form *kjøpa* of *kjøp* and the verb *kjøpe*, with a `kjøpa → kjøpe` note), cached separately.

`[cards.normal] show_markers` (default `true`) shows the text as written on the card front; `false` shows only the word (`skål`, `kjøpe`). The note identity always uses the text as written, so toggling it updates the same notes. Audio follows the front: Lexin's recording of the word when Lexin has it, otherwise text-to-speech of what the card shows.

`[cards.normal] form_links` (optional, default `true`): when the list on top of a card has several lines (*lyst is a word itself*, *lyst is the neuter form of lys*), each line is a button that scrolls to its entry, and ↑ there goes back (`link_forms` in `app/form_notes.py`). It is added only when a card is made, normal cards and the backs of reverse cards; saved results, the Dictionary page and `app.api` keep plain text. The buttons are inline JavaScript because links to `#…` do not work inside Anki, and they use no ids, so several cards can be on one page. `false` keeps plain text.

### Shared Lexin entries and offline inflected forms

Each Lexin entry (for example *gå*, verb) is stored once, compressed, in the `entries` table, together with the original page HTML. A Lexin result's `content` keeps its `gikk → gå` notes and holds an `<!--entry:ID-->` placeholder per entry; it is expanded when read, so cards get exactly the HTML that was fetched. `gikk`, `gått` and `går` therefore share one copy of *gå* instead of storing it three times. `entry_forms` indexes every form in every stored entry's inflection table.

With `sources.lexin.offline_forms = true` (default), an inflected form that was never looked up is answered from that index without opening Lexin: `gikk` is built from the saved entries of *gå*. This only happens when the word is not itself a stored headword and `variant` is not `"both"`. Such results are marked *offline* on the Database page (filter **Offline**, badge `Offline → gå`). They can miss a meaning whose entry was never saved (for example *dokumenter*, also the imperative of *dokumentere*); **Fetch again** asks Lexin. `false` always asks Lexin.

Even with `offline_forms = false`, when Lexin answers and has no match for a word the saved entries know as an inflected form (for example `grip`, the imperative of *gripe*, beyond Lexin's first results), the answer is built from the index and marked offline (*Lexin had no match*). Timeouts and errors never do this. **Fetch all offline answers again** skips these, since Lexin was already asked.

To ask Lexin again for every offline answer (for example after turning `offline_forms` off for your own runs, keeping the index for a copy of the database used elsewhere), use **Fetch all offline answers again** on the Database page or `python main.py --refresh-offline`; Stop keeps the rest for later.

Results saved before 5.12.0 keep their old layout until you run **Upgrade storage** on the Database page or `python main.py --upgrade-cache`. It first copies the database to `dictionaries.before-<version>.sqlite3`, then converts every Lexin result (reading back exactly the same HTML) and compacts the file. Versions of an entry that differ only in Lexin's search marks (the highlighted search word, read-aloud and matched-row marks, which cards do not show) are stored once. On a real 340 MB cache the stored Lexin text went from 163 MB to about 15 MB (6,667 → 5,001 entries) and the file to 213 MB; most of the rest is audio backups.

For reading the database from other programs (a bot or a website), see the [database guide](docs/database.md) ([فارسی](docs/database_fa.md)); `--upgrade-cache` also copies it next to the database file.

### A word that is also a form of other words

`var` is an adjective, the past tense of *være* and the imperative of *vare*. With `sources.lexin.also_forms = true` (default) the card shows all of them, each meaning once: the first `form_entries` Lexin results are checked for the typed word in their inflection tables even when it has its own entry, and when a result is shown, saved entries of other base words whose tables hold the word are added (`var → være`). Entries with the same visible text are never repeated. The additions are made when a result is read, so saved results stay as fetched, follow the form index as it grows, and `also_forms` does not change cache keys. `false` shows only the word's own entries.

### Words no dictionary has

With `output.skip_not_found = true` (default) a normal word for which every enabled dictionary answered without a result (and that has no Meaning; after a timeout or error the card is kept) is left out of the deck instead of becoming an empty card. The log prints `SKIP no dictionary has this word`, the error file lists it under `not_found` and the run report marks it as not saved. When saved words differ from it only in å/æ/ø or their typed forms (`aa`, `ae`, `oe`), they are suggested: `kjott` → *did you mean kjøtt?*. `false` keeps the old behaviour.

### Lexin in Persian and Ukrainian

`sources.lexin.translation` chooses the language of the Lexin field: `english` (default), `persian` or `ukrainian` (Lexin's `bokmal-persian`, `nynorsk-ukrainian`, ... dictionaries). The card structure stays the same: the Lexin field holds one language, so a card never mixes English and Persian. Persian text is marked `dir="rtl"`.

Each language is saved separately: its results have their own cache key (English keys are unchanged), and its saved entries carry their own variant (`bokmal-persian`), so offline answers and the form index of one language never use another's entries. The Database page shows the language of each Lexin result.

The Dictionary page has a dictionary picker: the dictionaries on in the settings, or any single one (Lexin once per language), on or off. The choice is remembered in the browser.

**Lexin in other languages** (Database page) and `python main.py --fetch-lexin persian` (or `ukrainian`) look up every Lexin base word saved in English (the headwords of saved entries: *hus*, not *husene*) in that language too and save it, text only (an inflected form shows its base word's entry, which is then found saved, or answered offline from the form index): no recordings are downloaded, the Norwegian ones are shared by file name, and table play buttons are added for recordings already saved. Words already saved in that language are skipped, so Stop and a later start go on where it stopped. **Fetch all offline answers again** refreshes each offline answer in its own language. The Database overview counts Lexin per language (one row each, with its own **Recheck not found**); the language is read from the cache key.

### Lexin's recordings for saved tables

**Lexin recordings for inflection tables** (Database page) and `python main.py --fetch-lexin-audio missing` fetch Lexin's own recordings for the forms of saved inflection tables that have none; `input` does it for the words of the input file (base words and inflected forms) and `all` for every saved word, and both also replace Google's recordings. Words are taken in alphabetical order; the database is first copied, once, to `<name>.before-lexin-audio.sqlite3`. `--limit 200` stops choosing words after about 200 forms. Each base word's page is opened once and its play buttons clicked in turn, muted and at 16 times the speed, because Lexin's player takes a click during playback as "stop". A form is saved as `lexin_table_no_…mp3` in the database's audio folder and in the database, and its cell is updated in every Lexin translation; the entry keeps its ID and nothing else in it changes. A replaced Google recording stays in the database. Forms Lexin does not give keep what they have. The parallel lookups, proxies and pause of the settings apply, and Stop (Ctrl+C) and a later start go on where it stopped. Cards already in Anki get the recordings when the deck is made and imported again.

### Inflected forms in Lexin

When Lexin has no exact headword for the input (for example *gikk*, *husene*, *bøker*, *større*), the first `sources.lexin.form_entries` results (default 3; `0` = off) are checked for the input in their inflection table. Matching entries are used with a short note above them, such as `gikk → gå`; when several base words fit (*bøker*: *bøk* and *bok*), all are shown. Related results that only mention the form in an example are not matched. The Lexin headword recording says the base word, so for an inflected form the card's pronunciation comes from the next provider in `[audio.word]` (for example Google TTS saying *gikk*). An exact headword always wins.

Cards, the Dictionary page and search results write the note out: *gleder is the **plural indefinite** form of **glede** (flertall ubestemt form)*. The form is read from the headings of the entry's own inflection table (`app/form_notes.py`), and for Fastdic and Oxford from the forms the card lists, when the result is shown, so saved results need no new lookup. A word that is a form of both a noun and a verb gets one line for each. When the word can be several things, one list on top of the card names them all (*lyst is a word itself: noun*; *lyst is the neuter form of lys*; *lyst is the past participle form of å lyse*) and a short note (`lyst → lys`) stays above each group of entries. When the result does not list the form, the list says *meg is a form of jeg*, or, for a single note, the plain `word → base` stays.

"Not found" results saved before form checking existed, or with a different `form_entries`, are checked again automatically; found results are kept, so changing this setting does not refetch the whole cache.

### Exact Lexin matching

Lexin inspects only the first two result entries on the initial page and keeps those whose Norwegian headword exactly matches the input (case/Unicode/whitespace normalized). It never visits later result pages or scans later entries. Each matching entry keeps its definition, examples and inflection table; English-only matches and compounds are excluded. One headword pronunciation is used on the front, while enabled table pronunciation is processed for each retained entry. Existing Lexin caches, including older single-entry results, remain usable without refetching. To update an older word with both entries, explicitly clear that word's cache using the commands below.

### Clear one word from the cache

Remove all cache variants of one word without running the workbook or fetching sources:

```powershell
python main.py --clear-cache hus --source lexin
python main.py --clear-cache hus
```

The first command affects Lexin only; the second affects all sources for that word. The configured database path is respected, even when caching is disabled. Related media references and unused binary backups are removed from the database; local audio/image files remain. A subsequent normal run fetches the deleted dictionary result again.

### Clear one dictionary from the cache

Remove every cached result of one dictionary, for example images after turning `sources.images` off:

```powershell
python main.py --clear-source-cache images
```

Other dictionaries keep their cached text and audio, so later runs stay fast. Database backups used only by that dictionary and its unused archive files in a `Cache/media` folder left by an older version are removed, and the database file is compacted (`VACUUM`) so it actually shrinks. The `Audio`/`Images` folders and existing cards are not touched. If the dictionary is enabled again, its results are fetched again.

### Manual SQL maintenance

For manual deletion in DB Browser's **Execute SQL**, explicitly remove child references too (some connections disable foreign keys), then save using **Write Changes**:

```sql
BEGIN;
DELETE FROM result_media WHERE key IN (
  SELECT key FROM results WHERE source = 'lexin' AND lower(trim(word)) = 'hus'
);
DELETE FROM results WHERE source = 'lexin' AND lower(trim(word)) = 'hus';
DELETE FROM assets WHERE NOT EXISTS (
  SELECT 1 FROM result_media WHERE result_media.digest = assets.digest
);
COMMIT;
```

The CLI also handles Unicode normalization and case folding for words beyond this ASCII example. Close DB Browser after saving before using the CLI or running the application.

## Development

`main.py` runs the pipeline, `app/app_config.py` validates settings, `app/sources.py` contains the source catalog/adapters, `app/lexin_scraper.py` handles Lexin, and `app/anki_exporter.py` builds Anki cards. Imports do not start browsers or read input files. Browser resources are created on demand and closed after processing.

```powershell
python -m unittest discover -s tests -v
```

`main.py` is the application entry point. Use `config.toml` for everyday settings.

All supporting Python modules live in the `app/` package; automated tests live in `tests/`. The repository root contains only `main.py` as a Python file. The version is `app.__version__`, which `main.VERSION` and `pyproject.toml` read.

### Using this repository as a library

Other projects, such as a separate flash-cards renderer, can reuse the dictionaries, audio, images and cache without copying code. Place the project next to this folder and install this repository into that project's environment in editable mode, so changes here are used immediately:

```powershell
python -m pip install -e ../Meaning-Ankidroid
```

For a server or GitHub Actions, pin a release instead: `pip install "meaning-ankidroid @ git+https://github.com/<owner>/Meaning-Ankidroid@v5.5.0"`.

Import only `app.api`; other modules are internal and may change. `API_VERSION` increases when the API changes incompatibly.

| Name | Purpose |
| --- | --- |
| `load_settings(path, check_files=False)` | Validate this repository's `config.toml`; the Excel input and style files are only checked with `check_files=True` |
| `enabled_sources(config)` | Enabled sources compatible with `language.source`, in config order |
| `read_input_words(config)` | Vocabulary words from the configured workbook |
| `Lookup(config)` | Context manager; `lookup.word(word, sources=None, audio=True)` returns a `WordResult` |
| `lookup.images(term)` | Image search for any term (for example a word's English meaning) with the `[sources.images]` options, which must be enabled; returns an `ImageResult` (`term`, `status`, `paths`, `credits`, `message`, `cached`, `issues`), cached by term |
| `sanitize_html(markup)` | Safe HTML for user-written content such as a Meaning cell (the `[meaning] html = true` rules) |
| `excel_formatted_cells(path, sheet, column, cells)` | Excel formatting as HTML for the given `{row: text}` cells of a 0-based column (bold, italic, underline, strike-through, colors, fill, size, font; `.xlsx`/`.xls`); returns only formatted cells |
| `WordResult` | `word`, `language`, `translation_target`, `sources`, `audio` (MP3 path or `None`), `images` (paths), `issues`; `found()` and `source(name)` helpers |
| `SourceResult` | `name`, `title`, `rtl`, `status` (`ok`/`empty`/`fail`), sanitized `html`, `message`, `cached` |

**Contract tests.** `tests/test_contract.py` checks what other projects rely on beyond the names above: the `app.api` signatures and result fields, the Lexin card HTML structure (`ul.search-table` per entry, `dt`/`dd` rows labelled `oppslagsord`/`ordklasse`/`forklaring`, `.grunnform`, `.pronunciation`, `table.inflection-table` with `audio[src]` form pronunciations; checked against the saved original entry in `tests/fixtures/lexin_hus_entry.html`), the image result HTML (`.image-result img[src]`, `.image-credit`) and the config keys flash-cards uses. A failure there means the change would break flash-cards: update it as well (its `tests/test_meaning_contract.py` runs the same checks from its side), and for incompatible `app.api` changes raise `API_VERSION` and release a MAJOR version.

All dictionary, audio, image, cache and network behavior comes from `config.toml`, and relative paths stay relative to it, so the consumer shares `Cache/dictionaries.sqlite3`, `Audio` and `Output/media`. The consumer's own configuration should contain only its presentation settings plus the path to this `config.toml`. Use one `Lookup` per thread. Run tests from the repository root with `python -m unittest discover -s tests -v`. Configuration, workbooks, styles, media and the existing dictionary database keep their paths.

Exercise prompts (`type`, `sentence`, `gap`) retain direct Excel text formatting on the front: whole-cell and partial-text bold, italic, underline, strike-through and font colors; XLSX also retains solid cell fills and custom font sizes/families. Rich-text XLSX requires `openpyxl>=3.1.5` from requirements.txt. Gap markers work even across formatted runs. Plain question/answer values remain separate for speech, native typing and stable note identity. Listening prompts stay hidden on the front. Normal vocabulary cards retain their shared appearance. Conditional formatting, borders and spreadsheet geometry are not copied. The input workbook is read without being modified.

| File | Purpose |
| --- | --- |
| `config.toml` | The only file you edit for everyday settings |
| `Template.xlsx` | Blank five-column input template; copy to Input.xlsx |
| `main.py` | The only file you run |
| `app/app_config.py` | Configuration validation |
| `app/api.py`, `pyproject.toml` | Supported library interface and packaging for other projects |
| `app/sources.py` | Dictionary and audio adapters |
| `app/lexin_scraper.py`, `app/oxford_scraper.py`, `app/ordbokene_scraper.py` | Dictionary-specific extraction |
| `app/card_parts.py` | Shared Fastdic/Oxford card design pieces (part-of-speech groups, tags, forms, examples) |
| `app/parallel.py` | Parallel lookups: helper workers, per-worker proxies, live worker count |
| `app/image_sources.py` | Google/Commons/Bing image downloading |
| `app/anki_exporter.py` | Stable Anki model and package generation |
| `app/console_report.py` | Console progress and final run summary |
| `Styles/cards.css` | The shared card style |
| `tests/test_*.py` | Automated tests |

See [release notes](CHANGELOG.md) for version changes and migration details, and [the release policy](RELEASING.md) for publishing conventions.
