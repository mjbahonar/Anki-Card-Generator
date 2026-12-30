# Release notes

## v5.33.2 — 2026-12-30

A review of the whole program; no new features.

- **Fixed**: *Fetch again* (and `--refresh-word`) deleted the saved result before looking the word up, so it was lost when the dictionary could not be reached. The saved result now stays until a new one is saved.
- **Fixed**: stopping a run before any dictionary had answered for a word left a blank card for it in the partial deck, which could replace a good card in Anki.
- **Fixed**: a word whose lookup failed at first and that the second try showed to be in no dictionary was reported as *failed again* and kept as a blank card. It is now left out, as other unknown words are.
- **Fixed**: fetching many words could wait forever when the number of workers was lowered and raised again near the end.
- **Fixed**: several workers that needed the same recording at once could get a *permission denied* error.
- **Fixed**: the user name and password of an `http://` proxy did not reach the browser. The browser cannot use a SOCKS5 proxy with a password; the program now says so.
- **Fixed**: an Excel cell with a gradient colour stopped the run.
- **Fixed**: in the `.xlsx` output, a text beginning with `=` became a formula, and invisible control characters made the file fail. Texts too long for an Excel cell are now reported.
- **Fixed**: the run report showed `reverse` cards as *exercise card* and hid what their dictionaries answered.
- **Fixed**: the search of the Database page did not match *Å*, *Æ* and *Ø* with small letters, and a slow answer to an earlier search could replace the newer one.
- Known limitations: as in v5.33.1. The cards were not tried inside Anki or AnkiDroid.
- Tested: 597 unit tests, `--check`, flash-cards' 58 tests; a browser lookup through a local proxy with a password. The fix for slow search answers was not tried in a browser.

## v5.33.1 — 2026-12-30

A second review of v5.33.0; no new features.

- **Fixed**: when Python could not say whether the program's browser is installed (seen once on a busy computer), the window took it for missing and started the 300 MB download. It now asks again, and downloads by itself only when the browser is known to be missing.
- **Fixed**: a wrong proxy address of a worker that is not in use kept the settings from being saved without being visible. That worker is now shown.
- **Fixed**: the run report could mark a `reverse` card as left out when a `direct` card of the same word was.
- **Fixed**: the line *Looking in the saved words* was repeated for every unknown word on a `direct` row.
- **Fixed**: on a phone, the log left a strip of the page uncovered, and the page names of the macOS look were cut off at the bottom.
- Known limitations: as in v5.33.0. Why the browser check failed that once is not known; it could not be made to happen again.
- Tested: 583 unit tests, `--check`, flash-cards' 58 tests; a deck of 13 unusual rows (two words in one cell, capitals, *å*, spaces, words no dictionary has) made with Lexin; the window at phone width in all three looks.

## v5.33.0 — 2026-12-30

- **`direct` cards from the word alone**: write only the Norwegian word (*første*) and leave Answer empty. The card asks its meaning (*first*); the back has the word, its recording and its whole dictionary card. A word with several meanings gets a line for each. A meaning in Word (*know*, or Persian) still gives a card with only its words, as in v5.31.0.
- **macOS look** for the settings window, light and dark, next to Calm and Classic. The look and light/dark are now chosen from a list.
- **Find a setting**: a search box on every page (Ctrl+K). It finds a setting by its name, section or description, opens its page and marks it.
- **Easier to read**: languages show their names, not only codes (*no · Norwegian*); choices and help texts use plain words instead of `config.toml` values; larger help text; only the workers in use are listed until you ask for the others.
- **On a phone or in a narrow window**: a shorter bar at the bottom, and no page is wider than the window any more.
- The icon of the browser tab matches the look.
- **Fixed**: after a word that was left out of the deck, the run report could show another word's base form for the words that followed.
- **Changed**: a word that is both Norwegian and English (*fast*) on a `direct` row with an empty Answer now counts as Norwegian. Write the answer yourself to ask the English meaning.
- Known limitations: a `direct` card needs a dictionary that gives a translation; without one the word is left out, and the log says why. The cards were seen in a browser, not inside Anki or AnkiDroid; the macOS look was not tried on a Mac.
- Tested: 581 unit tests, `--check`, flash-cards' 58 tests; a small deck with `direct` cards (a word, a meaning and an unknown word) made from saved Lexin words with their recordings; every page of the settings window in all three looks at phone and mid width in English, some also in Persian; every setting opened from the search box's list.

## v5.32.0 — 2026-12-27

- **The first start downloads what the program needs**: missing Python packages, then the browser that reads the dictionaries. Only what is missing is installed. On Windows, the new `Start.bat` opens the program and offers to install Python when there is none. `python main.py --setup` does the same without the window.
- **New Setup page** in the settings window: what is installed and what is missing with a Download button, every file and folder the program uses with a Browse button (word list, database, audio, output, Anki media, card style), and a button that makes the first `Input.xlsx` from the template.
- **Use a browser you already have**: new optional `runtime.browser` (empty = the downloaded Chromium, as before; `chrome`, `msedge` or a path). With Chrome or Edge nothing needs to be downloaded.
- **Icon switches**: turn the icon on or off in the Start menu, on the desktop and in the program's folder.
- The Dictionaries page links to each dictionary's website.
- **Fixed**: with compact decks, a `practice.model_id_base` that gave the `direct` card type the compact note type's ID was not refused.
- Known limitations: packages are installed into the Python that starts the program. Folders and icons that belong to another computer have to be chosen again after importing settings. Icons and the Python offer are for Windows only; macOS and Linux were not tried.
- Tested: 571 unit tests, `--check`, flash-cards' 58 tests; a first run in an empty Python environment (packages and browser really downloaded), then a one-word Lexin deck with that browser and with Edge; a stopped download; the Setup page clicked through in English and seen in Persian and at phone width; `Start.bat` with Python, with only the `py` launcher and without Python. The Python installation itself (winget) was not run. During the test Lexin's recordings did not arrive, also with v5.31.0, so those decks were made without audio.

## v5.31.0 — 2026-12-27

- **New card type `direct`** (*Direct reverse*): a meaning on the front (*know*) and only its words on the back (*å vite*, *å kjenne*, *å kunne*), one line each with its recording. Write them in Answer with `;` between them, or leave Answer empty: the program then takes them from the Lexin words already saved, the more common ones first, and the log shows which. Rows with the same meaning become one card. It is a new note type; existing cards do not change.
- **Go on from where you stopped**: every run that makes a deck remembers the last word it did, for workbooks and text files; *Continue after the last word done* on the Input page sets First row below it. Optional `input.mark_last_row` (off by default) also colours that row green in the workbook.
- **File info** on the Input page: how many words a file has, the first and last one, how far you got, how many are new, card types, tags, sheets and rows with a problem.
- **Saved decks** are shown as tiles, with a search box for a long list; a new deck can get a random ID, and an ID or name already used is refused. Importing settings keeps every deck saved here.
- **Reverse cards with several words**: a tap on a word goes to its dictionary card, and the arrow goes back.
- **The heading over your own meaning** can be changed or left out for each run: `meaning.title` (*Heading on the card*).
- **Icon and Start menu**: `Add to Start menu.bat` makes a shortcut with the program's icon, also for the taskbar.
- **Fixed**: the words *null* and *nan* in a workbook were taken for empty cells, a tag `01` could become `1.0`, and a meaning `1` was read as `1.0`.
- **Fixed**: the arrow back to the list was an empty box on phones whose font lacks it; it is now drawn.
- **Fixed**: harmless workbook warnings no longer fill the log.
- Known limitations: only Norwegian (Bokmål) answers are found by the program, and only for meanings Lexin gives as a word's main meaning; check them in the log. A workbook made from an older template needs `direct` added to its list of types (Sheet2, A6). The new buttons and the direct card were seen in a browser, not yet inside Anki or AnkiDroid.
- Tested: 543 unit tests, `--check`, flash-cards' 58 tests; a deck of direct cards made from a full copy of a 2.4 GB database, its recordings read back from the `.apkg`; the card in all seven styles, light and dark, at phone width; a coloured copy of a workbook opened and saved in Excel; the new buttons clicked in a browser.

## v5.30.0 — 2026-12-23

- **Go from the log to a setting**: in the settings window, every line of Check (and of the summary a run starts with) goes to its setting when clicked: the page opens and the setting is marked for a moment. A line with several values has a link for most of them: each dictionary, the file, the sheet and the rows, both languages, each tag. A setting named in an error message (`input.file`) is a link too.
- Check also says whether your own meanings are used, how many words are looked up at once, and how often Telegram gets a report (never the address of a proxy or the group's ID).
- **Tags on the card**: new `anki.show_tags` (optional, off by default; *Show the tags on the card* on the Output & deck page) shows each card's tags at the bottom of its back, above Info, without its card type's own tag. Fields, templates and note identities do not change; cards already in Anki get the line when they are made and imported again.
- **Dictionary page**: the list of what a word can be (*lyst*: a noun, the neuter of *lys*, the past participle of *å lyse*) goes to each entry when clicked, and ↑ goes back, as on cards since 5.29.0.
- **Lexin's voice before Google's for an inflected form**: *gleder* looked up as a word of its own now plays Lexin's recording from the inflection table when Lexin has no headword recording. Cards already in Anki keep their recording until they are made and imported again.
- **README**: for any language, not only Norwegian and English, and how to ask for a language or dictionary or share a deck.
- Known limitations: tags changed later inside Anki do not change the line on the card. The buttons that go to an entry and the tags line were seen in a browser, not yet inside Anki or AnkiDroid.
- Tested: 514 unit tests, `--check`, flash-cards' 58 tests; every link of a Check clicked in a browser at desktop and phone size; the list of *lyst* on the Dictionary page; the tags line in all seven card styles, light and dark.

## v5.29.0 — 2026-12-23

- **Go to an entry from the list on top of the card**: on a card whose word can be several things (*lyst*: a noun, the past participle of *å lyse*, the neuter of *lys*), a tap on a line of the list goes to its entry, and ↑ there goes back. Also on reverse cards. Optional `cards.normal.form_links` (on by default; *Tap a form to go to its entry* on the Cards page) turns it off. Fields and note identities do not change; cards already in Anki get it when they are made and imported again.
- **Lexin's own recordings for saved inflection tables**: `python main.py --fetch-lexin-audio missing|input|all` (optionally `--limit N`) fetches them for forms without a recording, for the input file's words, or for everything, and puts them in the saved tables of every Lexin translation, word by word in alphabetical order. The Database page has a button for it, with the live log, Stop and the number of parallel lookups. The database is backed up the first time. Google's recordings are replaced on the cards but stay in the database.
- **Fixed**: opening the Database page of a big database blocked every save for minutes (*database is locked*); the overview now reads in short parts, and saves wait up to a minute for a busy database.
- **Fixed**: with *Table audio* on, Lexin gave a recording only for a word's first form (its player takes a click during playback as "stop"), so the rest came from Google. The imperative (`les!`) never got a play button, whichever recording it had.
- **README** says more clearly what the program is for, with a few common questions, in English and Persian.
- Known limitations: Lexin does not give a recording for every form; those keep what they have. The buttons that go to an entry were tried in a browser, not yet inside Anki or AnkiDroid.
- Tested: 505 unit tests, `--check`, flash-cards' 58 tests; the list on top of the card checked on 1,500 saved Lexin words and in a browser at phone size, light and dark; fetching recordings run with five workers on a full copy of a 1.8 GB database.

## v5.28.0 — 2026-12-18

- **Compact fields for a deck to share**: the decks in `anki.compact_decks` (optional; a switch for the active deck on the Output & deck page) make normal cards with only Word, Front, Back and Info, every dictionary together in Back, so AnkiWeb shows no empty columns. The cards look the same. Other decks keep their note type and identities. Check, every run and the run report say which fields a deck has.
- Known limitations: notes already in Anki keep the note type they were imported with; turning the switch on for such a deck does not convert them (Anki's Change Note Type can).
- Tested: 490 unit tests, `--check`, flash-cards' 58 tests; the same live Lexin and Dict.com deck made with both structures, every card (normal and all five exercise types) rendered from the `.apkg` pixel-identical, light and dark, with the same note identities; the switch checked in the settings window. Not imported into Anki or AnkiWeb itself.

## v5.27.0 — 2026-12-17

- **A subdeck for each tag**: new `anki.subdecks` (optional, off by default; *A subdeck for each tag* on the Output & deck page) puts each card in a subdeck named after the first tag of its row, or else the first of `anki.tags`; `::` nests. `anki.subdeck_tags` limits it to the tags you list (`A1, Kapittel*`). Check and every run list the subdecks with their number of cards. Note identities do not change; cards already in Anki are updated but stay in the deck they are in.
- Known limitations: a card is in one subdeck only, the first matching tag's; Anki does not move cards it already has (Browse, `tag:…`, Cards > Change Deck does).
- Tested: 482 unit tests, `--check`, flash-cards' 58 tests; live Lexin decks with every tag and with listed tags only, the subdeck of each card read back from the `.apkg`; the settings window checked in a browser. Not imported into Anki itself.

## v5.26.0 — 2026-12-17

- **Six more card styles**, light and dark, for every dictionary and card type: *Colours* (after Norsk Trainer's cards: each card type has its own colour, the question in a tinted box), *Calm* (warm paper, serif letters, every part in a sheet of its own), *Pink*, *Blue* (white letters on a blue box), *iOS* (white groups on grey) and *Ubuntu* (aubergine title bar, orange). `Styles/For Anki` has each style in one piece, to paste into Anki by hand (`python main.py --export-styles` writes them again). Choose one on the Appearance or Output & deck page; *Classic* looks the same as before and stays the default. Check and every run name the chosen style.
- A style can build on another one with `@import "cards.css";`, and exercise note types mark their card type (`kind-gap`, `kind-reverse` …) for styles to use. Fields, model IDs and note identities do not change.
- **Several words on one `reverse` card**: write them in Answer with `;` between them (*fast* → `rask; fort`). The front says how many words to recall; the back lists them with their recordings and dictionary cards. Cards with one word keep their identity.
- Known limitations: Anki keeps one style per card type, so importing a deck with another style changes the older cards of those types too. A style pasted by hand colours exercise cards by type only after a deck made with this version is imported.
- Tested: 473 unit tests, `--check`, flash-cards' 58 tests; text contrast and width of the six new styles measured at phone size, light and dark, with saved cards of Lexin, Oxford, Cambridge, Fastdic, Dict.com and Bokmålsordboka, made-up content for the dictionaries without saved cards, and every exercise type; a live Lexin deck with a two-word reverse card read back from the `.apkg`. Seen in a browser, not in Anki itself.

## v5.25.0 — 2026-12-16

- **Inflected forms are explained**: instead of `gleder → glede`, cards and the Dictionary page say *gleder is the plural indefinite form of glede (flertall ubestemt form)*, for Lexin, Fastdic and Oxford, also for words already saved (no new lookup). A word that can be several things gets one list on top (*lyst*: a noun itself, the neuter of *lys*, the past participle of *å lyse*), with the short note above each group; a form the dictionary does not list keeps the short note.
- **Tags for a whole deck**: new `anki.tags` (optional; *Tags for this deck* on the Output & deck page) adds tags to every card of a run, whatever the input file.
- **Check says what a run would do**: words, input, languages, dictionaries, recording order, deck, tags, outputs and database, in aligned lines; a run starts with the same summary.
- Known limitations: cards already in Anki change only when their deck is generated and imported again; other roles of a word that has its own entry are listed only when their entries are already in the database.
- Tested: 465 unit tests, `--check`, flash-cards' 58 tests; live decks of three words with the sentences and the tags read back from the `.apkg`; cards and the window checked light and dark in a browser, not in Anki itself.

## v5.24.0 — 2026-12-15

- **Text file input**: `input.file` can be a `.txt` file with one word per line and nothing else. Types, tags and answers still need a workbook.
- **New card type `reverse`**: the front shows the meaning (*to read*) and asks for the word; the back shows the word in Answer (*lese*) with its pronunciation and dictionary cards. New `[cards.reverse]` section (optional in existing settings files) and a fifth additive Anki model at the end of the range starting at `practice.model_id_base`; existing models, fields and notes do not change.
- **Calm theme for the settings window**, now the default, and a switch to the classic one; both have light, dark and like-Windows modes. The run log is a narrow column at the side that can be closed, sections fold, and the navigation moves to the bottom in narrow windows. Cards look the same as before.
- **The window opens as you left it**: theme, light/dark, log column and interface language are kept in `Cache/gui.json`, so they no longer depend on the browser or the port.
- Run log: `Saved:` lines show the file name (the whole path is in the tooltip).
- Known limitation: dictionary content keeps its own card colours inside the calm theme.
- Tested: 453 unit tests, `--check`, flash-cards' 58 tests; live runs from a three-word text file and from two reverse cards (checked in the HTML preview, not in Anki itself); the window checked in both themes, light and dark, English and Persian, wide and narrow, and after a restart on another port.

## v5.23.0 — 2026-12-15

- **Recordings live inside the database**: every recording a run uses is also kept in the dictionary database (new table `sound_files`; the same bytes are stored once), so the `.sqlite3` file alone holds its sounds. A file missing from `Audio/<database>` is written back when a card or deck needs it. `python main.py --pack-audio` puts the recordings already in the audio folders into their databases; the folders are left as they are.
- **Oxford and Cambridge headword audio** (`"oxford"` / `"cambridge"` in `[audio.word]`), and UK/US ▶ buttons on their cards. `audio.english_accent` now applies to them too.
- **Pages archived with saved entries are read from the database only**; nothing is written to `Cache/media` any more. A folder left by an older version can be deleted.
- **Anki media copies can be turned off** (`media.copy`, default `true`; the switch is in the GUI's Output & deck page, also for settings files that lack it). Database-only runs and helper workers never copy anything to Anki.
- **More words found**: hyphenated words are tried again with a space and without the hyphen; Oxford word-list spellings (*bid1*, *blackberrytm*, *bird-s-nest-soup*) and idiom-only pages; Cambridge idiom, phrase, phrasal-verb, collocation and examples-only pages. Cambridge pages are downloaded directly, with the browser only as a fallback, and an unknown layout fails at once instead of waiting.
- `runtime.lookahead` (default 200) sets how far helper workers go ahead. Lines about HTTP 429 name the worker, timeout messages say what kind of wait failed, and Import settings keeps `[monitor]`.
- Known limitation: run `--pack-audio` once before moving or deleting an audio folder from an earlier version; recordings not used since the update are only in the folder until then.
- Tested: 425 unit tests, `--check`, flash-cards' tests. All 571,000 recordings of four real databases packed, 200 from each compared byte for byte with the files; Oxford and Cambridge cards and their recordings rebuilt from the databases with the internet off.

## v5.22.0 — 2026-12-09

- **Up to 10 workers** (`runtime.parallel_lookups` 1–10, one proxy each in `runtime.worker_proxies`). The workers card shows 5 rows and **Show all 10 workers**; every worker gets its own share of the words.
- **Worker test shows the address sites see** (IP) next to each dictionary's time, and **Test all** tests every worker at once. While a run (or Lexin in other languages) goes on in the GUI, every worker is **tested automatically** every `monitor.test_every_minutes` (default 10); the results appear in the worker rows and the log.
- **Telegram reports** (Advanced page → *Worker tests and Telegram reports*): a bot posts to a group when a run starts, every `monitor.report_every_minutes` (default 15), when it ends and at once when a worker test fails or a worker is set aside. A report has progress, speed and time left, the worker test with IPs, the problems since the last report grouped by kind with their words, and the last log lines. The bot token is kept only in `.env` (`TELEGRAM_BOT_TOKEN`), never in `config.toml`; *Find group* reads the group ID. New `[monitor]` section in `config.toml` (optional; added by the card).
- **A worker whose connection stops working is set aside instead of stopping everything**: after 3 words failed in a row it rests 5 minutes (then 10, 20, 30 if it keeps failing) and tries again; the last working worker never rests. Only a dictionary that gave no answer for a connection reason counts (not images, inflection tables, recordings or "not in this dictionary"). In *Lexin in other languages* its failed words are tried once more by another worker, a worker that cannot start is no longer waited for, and the job stops only when every connection fails.
- **Google text-to-speech goes through each worker's own proxy** (it used the direct connection for every worker, so Google refused them all with 429). After a 429 that connection is not asked for 10 minutes, and the refusal is reported once instead of once per inflection form.
- Fixes: the GUI log no longer skips lines in very long jobs (over 20,000 lines); the progress shown during Lexin in other languages is the word only.
- Known limitation: inflection-table recordings that could not be made while Google speech was paused are not fetched again for words already saved.
- Tested: 383 unit tests (new: `tests/test_monitor.py`, `tests/test_google_tts.py`, set-aside and dead-worker cases in `tests/test_parallel.py` and `tests/test_lexin_languages.py`), `--check`, flash-cards' tests (56 of 58; the 2 PDF tests need `pypdf`, not installed here). Live: worker tests with IPs through 5 proxies, a Telegram test message to a group, the Lexin Persian fetch with 5 workers.

## v5.21.3 — 2026-12-08

- **Contents list on the Dictionary page**: each part of a card now shows its headword with a short, coloured part-of-speech tag (*book* `n.`, *book* `v.`, *never* `adv.`), for every dictionary that gives one: Fastdic, Cambridge and Oxford parts of speech, Oxford's other entries, and Lexin's entries (their Norwegian word class: *substantiv* → `n.`, *verb* → `v.`). Nouns, verbs, adjectives and adverbs each have their own colour, also in dark mode; the full name is shown on hover. Parts with no part of speech (Idioms, Phrasal verbs ...) keep their title.
- A **Back to top** button at the end of the list (Persian: «برگشت به بالا»). A click in the list now jumps at once instead of scrolling smoothly, which could stall.
- Tested: 352 unit tests, `--check`; in the GUI: *spille* (Lexin, v./n.), *never* (adv./interj.) and Back to top.

## v5.21.2 — 2026-12-08

- **Search finds what the new Cambridge and Oxford cards show**: their idioms and phrases (*by the book*, *bring somebody to book*, Cambridge's *books* "financial records"), the idioms and phrasal verbs they list, and Cambridge's American and Business English meanings are now indexed, and an opened hit scrolls to them. Before, the index read these cards as they were saved before 5.21.0, so a Cambridge line ending in ":" was not found in the opened card.
- **Only those cards are indexed again**: an index made by 5.21.0 or 5.21.1 queues just its Cambridge and Oxford results (about 50 in the databases tried, a few seconds) when the GUI is open and no run is going, or with `--build-search-index`; nothing is deleted or built again from scratch. Fastdic and Lexin are indexed as before. Fastdic cards still saved in an older design (about 25,000 in an English database) stay indexed from their saved text, which has the same meanings and examples; each is indexed in today's design when it is next used.
- Tested: 352 unit tests (new: Cambridge and Oxford lines and the partial re-index in `tests/test_search_index.py`), `--check`, flash-cards' 58 tests; on a copy of a real Template database: 12 Cambridge and Oxford results indexed again in 1 s, *by the book* found in both dictionaries' idioms and examples.

## v5.21.1 — 2026-12-08

- **Import settings no longer loses saved decks**: Import replaced the whole `config.toml`, so decks saved after the file was exported disappeared from `[anki.saved_decks]` (the decks in Anki were not touched). Import now adds the decks saved on this computer that the file lacks (by deck ID; the active deck too; a name the file uses for another deck gets " (2)"). It also keeps this computer's input workbook, database and Anki media paths when the file's path does not exist here, the worker proxies when the file has none, and `anki.model_id` / `practice.model_id_base` (other IDs would make Anki import every note as new). Everything else comes from the file, and the message after Import says what was kept. The previous file is still saved as `config.backup-<date-time>.toml`.
- A Dictionary page test could fail when two cards were saved in the same second (the newest is chosen by saved time); the test now saves them apart.
- Tested: 350 unit tests (new: the merge in `tests/test_gui_tools.py`), run 5 times in a row, `--check`, flash-cards' 58 tests.

## v5.21.0 — 2026-12-08

- **Search inside everything saved** (Dictionary page): the search box now also finds a word or phrase wherever a saved entry has it, in every database of the database folder (the open one first, then the others such as `Template.sqlite3`):
  - **compounds, idioms and examples**: *bokorm* is found in the entry *bok*, *lord it* in *lord*;
  - **phrases in other forms**: *komme igjen* finds the idiom *kom igjen!* in *komme* (forms from Lexin's inflection tables and the Fastdic and Oxford form lists), and the words of a phrase are also found apart in one example;
  - **meanings, so Persian finds the word**: *کتاب* → *book*, *سقط جنین* → *abort*. A word whose **main meaning** (the first meaning of each part of speech) matches comes before one where it is another meaning, and meanings before examples. Persian (and Ukrainian) text is searched only in the saved data, without a lookup; ي/ی, ك/ک, short-vowel marks and the half-space do not matter.
- **How hits are shown**: one line each (headword, dictionary, the text with the match highlighted), grouped as *Headwords containing it*, *Words whose main meaning has it*, *Words whose other meanings have it*, *Compounds and idioms with it* and *Examples with it* (folded), 3 per group with **Show more**. The closest come first: a meaning that is exactly the word (*روزنامه* → *avis*, *newspaper*) before one that has it in a list or a longer text. A line opens the saved card, sounds included, scrolled to the line the hit came from and highlighted; **Back to the results** returns to the list as it was (open groups, more rows, scroll position) with that line marked. When the word itself is found, its card is shown as before with a folded strip **Also appears in N other places**. The same line saved in two databases (a copy) is shown once.
- **Choose where to search**: chips under the search box turn each database on or off (remembered in the browser), and the whole page follows them: the hits, the word's card and the dictionary picker. The picker lists every dictionary saved in the chosen databases (each Lexin language on its own: Lexin · English, Lexin · Persian ...), then the others that can be looked up online, with *on* next to those on in the settings. Choosing one dictionary shows its saved card from the chosen databases (Fastdic chosen: the Fastdic card, not Lexin); the open database still looks up what it has not saved, but only when it is chosen. A database that is not open is only read.
- **One card per dictionary, with its sound**: when two chosen databases have the same dictionary's card for a word (a copy such as Template keeps an older one), only the newest is shown, so Fastdic no longer appears twice. Nothing is copied between databases: cards from a database that is not open are only read. The word's sound button is back for saved words: the recording is found in the chosen databases' audio folders (also for a search hit's card), not only when the open database looks the word up.
- **Contents on the left**: a long answer gets a list beside it (wide windows): the word, *Also appears in*, each dictionary and the parts of its card (parts of speech, word family, idioms ... or Lexin's entries with their meaning). A click jumps there, and the part in view is marked; the dictionary pills under the word jump too.
- **Cambridge in the new card design**, like Fastdic and Oxford: headword with UK/US pronunciation, each part of speech in its colour with Cambridge's guide words (TEXT, IN COVER ...) as headings, numbered meanings with level, grammar and labels, examples with their pattern (*happy marriage* They had a happy marriage.), idioms and phrases before their meaning, then **Idioms**, **Phrasal verbs** and related words, and the **American English** and **Business English** meanings the main dictionary lacks. Saved Cambridge results are rebuilt from their saved page without a lookup (cards saved without one get the same look from their own meanings).
- **Oxford cards show the entry's idioms** (each with its meaning, labels and an example) **and its phrasal verbs**; saved cards are rebuilt from their pages.
- Cards from a database that is not open, and search hits' cards, were shown in the old design when their result was saved before it (Fastdic, Oxford): they are now rebuilt for display like the open database's (not saved there).
- The row opened last is marked more clearly after **Back to the results** (tinted, with an accent bar).
- **Stop on the Dictionary page**: while a word is looked up, **Look up** becomes **Stop**. The page is free at once and the lookup ends at its next step, like Skip in a run. Before, a Lexin that could not be reached kept the page busy, and every later search waited behind it, until the GUI was closed.
- **Search index, built once**: the search uses an SQLite full-text index kept in each database in four new tables (`search_docs`, `search_refs`, `search_queue`, `search_info`) with triggers on `results` and `entries`. Saved results, entries, cards, fields and note identities are not changed. When the GUI is open and no run is going, it first copies each database to `<name>.before-search-index.sqlite3`, then builds its index in the background (during a run it goes on slowly and starts no new database); `python main.py --build-search-index` does the same from the command line. New results are indexed when they are saved, by a run or the Dictionary page, and the triggers queue changes made by older versions too. The page says which databases are still being indexed.
- Cards from another database play their sounds from that database's audio folder (`/media/<name>?db=<database name>`).
- Tested: 349 unit tests (new: `tests/test_search_index.py`, search endpoints and Stop in `tests/test_gui.py` and `tests/test_gui_tools.py`, the Cambridge card and Oxford idioms in `tests/test_card_design.py`), `--check`, flash-cards' 58 tests; in the GUI on a copy of Template: *کتاب* → *book* (main meaning first, then other meanings, examples folded), a hit's card with its database and sound, *bok* with its card and the strip (*bokorm*, *bokmerke* ... in Lexin English and Ukrainian), a database without index backed up and indexed in the background, Lexin · Persian and database chips narrowing the hits, Fastdic chosen with only the English copy on → *book*'s Fastdic card and the picker listing that database's Cambridge, Fastdic, Oxford and three Lexin languages, *book*, *happy*, *never*, *always*, *abbreviation*, *arise* and *house* with every dictionary: one card each, the sound button on all, Cambridge and Oxford in the new design with idioms, phrasal verbs, American and Business English, and the contents list, a hit's card scrolled to *bokmesse* and Back to the open list, Stop during a Lexin lookup in three languages (page free at once, the next search answered); on a real 1.2 GB Lexin database (backup made first, 27,854 results and entries indexed in about 6 minutes; the last 17,581 took 2.5 minutes with the command line's batched writes): *bokorm* → the compound in *bok* (English and Ukrainian), *komme igjen* → *kom igjen!* in *komme*, *sykehus* → the compound in *hus* and 7 examples; one word answers in 0.02-0.07 s, a phrase in 0.05-0.26 s.

## v5.20.1 — 2026-12-07

- **Words already in the database are about 100 times faster again**: for every Fastdic or Oxford word, the check for saved words it is a form of (*absorbed → absorb*, new in 5.20.0) first read every saved page of that dictionary to find any not yet indexed, about 0.6 s a word in an 80,000-word database, so a run of saved words went at about 40 words a minute. That check now runs once per run and reads only the keys; new results are indexed when they are saved, as before. Parallel workers that start together no longer each run it.
- Tested: 329 unit tests, flash-cards' 58 tests, `--check`; a run of 60 saved words from a 78,000-word English database: 3.6 s for all 60 (was about 1.4 s a word), with 1 and 5 workers, cards identical to those the previous version made, and to each other.

## v5.20.0 — 2026-12-07

- **Parallel lookups are much faster**: the helpers now also download each word's recording, so the run finds it ready and does not pause after the word. Before, only the run downloaded recordings, one word at a time with the pause after each, so 4 workers did no more than about 23 words a minute (as many as 1). The Fastdic recording is also read from the page just looked up instead of opening the page a second time.
- **Up to 5 words looked up at once** (`runtime.parallel_lookups` 1-5, five proxies in `runtime.worker_proxies`); the Advanced page card and the *At once* list next to Stop offer 1 to 5.
- **Worker settings during a run**: the parallel lookups card can be saved while a run goes on (other settings still wait for the run to end). A new count applies from the next word, and new proxies too: each worker, including one started from the *At once* list, uses the saved connection from its next word (the log says *Worker 2: new connection ...*). Each word's log line names the connection that worker really used (it named the one config.toml had when the run started, so a worker given a proxy during the run still showed *direct*).
- **Wait after "too many requests" in minutes** (`runtime.rate_limit_wait_minutes`, 0-30, decimals allowed, default 0.5): doubled each try, each wait at most 30 minutes. Settings saved by v5.19.0 (`rate_limit_wait_seconds`) still work.
- **Fastdic cards show more of the page**: after the meanings, **Word family** (adapt, adaptable, adaptation ... by part of speech), Fastdic's *English to English* part (each meaning in English with its synonyms and antonyms), **Collocations**, **Phrasal verbs** and **Idioms**, with their Persian meanings; meanings also get Fastdic's *formal* / *informal* tag and its short notes ("British spelling: annexe"). These were always saved with the page, so saved words get them without a lookup the first time they are shown (for example *lord*: master · leader, ruler ...; *the lords*; *lord it (over)*). A survey of 3,000 saved pages found no other parts worth a card (citations, nearby words, FAQs, ads, pictures and example recordings are left out).
- **English only** (`sources.fastdic.english_only`, off by default): Fastdic cards without Persian: English meanings moved up under the headword, the English examples, the forms with English names (*plural*, *past simple* ...), and collocations, phrasal verbs and idioms in English. Only about 4 in 10 words have English meanings on Fastdic; turn Oxford or Cambridge on for the others. Like the parts below, it only changes what cards and exports show: every page is always saved in full, with the Persian.
- **A new look for these parts**: each in its own framed box, the English meanings numbered with their part of speech and coloured synonym and antonym chips, light and night mode.
- **Choose the parts** (`sources.fastdic.word_family`, `english`, `collocations`, `phrasal_verbs`, `idioms`, all on by default; Dictionaries page): a part turned off is left out of cards and exports only. Every part is always saved, so changing them needs no lookup and keeps the cache keys.
- **Smaller database without ads**: saved Fastdic pages no longer keep its ads (banners, the AI tool box and their pictures), meaning pictures, citation or nearby-word boxes, and their pictures are no longer downloaded. **Compact file** removes them from pages saved earlier: a copy of a 24,000-word database went from 270.8 to 203.5 MB, the 1.8 MB of ad pictures went with it, and the 400 cards compared were identical.
- **A word that is also a form of another word gets both**: *absorbed* has its own Fastdic page (adjective, "absorbed in") and is also the past of *absorb*, so its card is followed by *absorbed → absorb* when *absorb* is saved (Fastdic and Oxford, single words, no lookup).
- **No more odd form matches**: *absorbs* was answered with both *absorb* and *absorbed*, because Fastdic's adjective page *absorbed* also lists *absorbs*; a word that is itself a form of another match is now left out, so *absorbs → absorb* only.
- **Database page**: *Word forms* also counts Fastdic and Oxford forms (it showed 0 for English databases). *Audio files* now counts the recordings in the audio folder, where they are kept (it counted recordings inside the database only, so 0), with the number per provider (Fastdic, Google, Lexin), for the open database's folder. *Stored media* were Fastdic ad pictures, not recordings.
- **Each database has its own audio folder**: recordings are saved in `Audio/<database file name>` (for example `Audio/dictionaries+Lexin` and `Audio/dictionaries-English`), so a database and its recordings can be moved to another computer or a server together. Opening another database on the Database page switches the folder too. **Migration:** run `python main.py --split-audio` once (add `--dry-run` to only see what would move). It moves the recordings from the shared `Audio` folder to the database that names them, or else by the language in the file name (`google_tts_no_...` → the Lexin database, `fastdic_us_en_...` → the English one). Nothing is overwritten, databases are not changed, and files it cannot place stay where they are. Until it is run, recordings still in `Audio` are downloaded again when needed. Cards, fields and note identities are unchanged.
- **Proxy Test button** opens the dictionaries that are on (up to 3) instead of Lexin, and shows each one's time or error, for example *Fastdic: HTTP 429 (too many requests)*.
- **Import settings** (Advanced page) and the Database page buttons were left greyed out after a run ended until the page was opened again; they now come back as soon as the run ends.
- Tested: the split of a real `Audio` folder (158,514 recordings: 79,977 to the Lexin database, 78,537 to the English one, none left), every headword sound the Lexin database names found in its new folder; 324 unit tests, `--check`, flash-cards tests; *lord*, *adapt* and *abandon* rebuilt from saved pages, with and without English only, light and night mode; a copy of a 8,200-word Fastdic database: *absorbed* → own card + *absorb*, *absorbs* → *absorb* only, *lord* with synonyms, collocations and idioms; the Test button reached Fastdic. In the GUI: 5 workers on the card and next to Stop, the worker count saved during a run (the run went to 3 workers), Import enabled again right after Stop.
## v5.19.0 — 2026-12-05

- **Waiting after "too many requests"** (HTTP 429): the dictionary is asked again after `runtime.rate_limit_wait_seconds` (default 30), twice as long each time (30, 60, 120 s), up to `runtime.rate_limit_retries` times (default 3); a site's *Retry-After* is followed up to 5 minutes. The wait does not use up the source time budget, and Skip and Stop work during it. The log shows each wait.
- **A refused word is never lost**: it keeps its card, its line says *Card added without Fastdic · tried again at the end of this run*, and after the last word every failed lookup (too many requests, a dropped connection ...) is tried once more before the files are written. One that fails again stays out of that card only, is never saved as *not found*, and is looked up again next run.
- **Random pause** (`runtime.random_delay`, off by default): adds a random 0 to 1 second to `word_delay_seconds` after each word (helpers and Lexin in other languages too), so lookups come at a less even rhythm.
- **Smaller database**: pages saved with Fastdic, Oxford and other dictionary results no longer keep icons (SVG), scripts, styles or Fastdic's search, FAQ and citation boxes; cards and word forms are built from them exactly as before. **Compact file** (Database page) slims pages saved earlier. A database of 1,060 Fastdic words went from 40.2 MB to 17.3 MB (about 33 KB → 10 KB per word); all 1,058 cards and word-form lists rebuilt from the slim pages were identical.
- Oxford word forms also include plurals given inside a meaning (*mouse*: *mice*, *mouses*), so *mice* is answered from the saved *mouse*. The word-form index of an existing database is rebuilt from the saved pages the first time forms are asked for (no lookup).
- Tested: 298 unit tests, `--check`, flash-cards tests; a live Fastdic lookup that got HTTP 429 waited 30 s and 60 s and asked again; the slim database (40.2 → 17.3 MB) gave identical cards and word forms.

## v5.18.0 — 2026-12-05

- **New card design for Fastdic and Oxford**: the headword with UK/US pronunciation and its other forms (past simple, past participle, *-ing*, plural, comparative ...) at the top, then the meanings grouped by part of speech, each in its own colour (verb blue, noun green, adjective purple, adverb orange), with grammar, level (A1 ...) and subject tags and the examples under each meaning (Fastdic: English, then the Persian translation right-to-left). Oxford numbers its senses under its own headings and shows grammar patterns; Oxford cards are English only (no Persian labels). Light and dark (Anki night mode). Styles are in `Styles/cards.css`; fields and notes are unchanged.
- Fastdic and Oxford results saved earlier get the new design from the pages saved with them, without a lookup, the first time they are used (a run, saved forms, or the Dictionary page). A result saved without its page keeps its old card; *Fetch again* on the Dictionary page renews it.
- Check and Run stop with a clear message when every enabled dictionary is for another language (for example Oxford or Fastdic with `language.source = "no"`), instead of making a deck of empty cards.
- Oxford and Fastdic: a word they do not have (Oxford's spelling suggestions or no matching entry; Fastdic's HTTP 410) is now *not found* instead of an error, so it is left out of the deck and saved as not found like Lexin's. Connection problems are still errors and keep the word.
- Tested: 283 unit tests, `--check`, flash-cards tests; live Oxford and Fastdic lookups (run, arise, children; at-one-time, a-big-girls-blouse and accessory-work are not found in Oxford), saved results rebuilt in the new design, no Persian in Oxford cards.

## v5.17.0 — 2026-12-05

- **Parallel lookups** (`runtime.parallel_lookups`, 1-3, default 1): helper workers look the next words up ahead of a run and save them in the dictionary database; the run stays in Excel order and finds them saved (Skip, Stop and the report work as before). Also for **Lexin in other languages**. A warning is shown when dictionaries other than Lexin are on, since those sites may block fast lookups. Needs the dictionary cache. While a run goes on, **At once** next to Stop changes the number from the next word.
- **Parallel lookups card** (Advanced page): choose 1, 2 or 3 workers and, for each worker, *Direct*, *HTTP proxy* or *SOCKS5 proxy* with host and port (v2rayN's 127.0.0.1:10808 / 10809 are filled in) and a **Test** button that opens Lexin through that connection. Wrong ports are marked and block Save.
- **Proxy per worker** (`runtime.worker_proxies`): for example `["", "socks5://127.0.0.1:10808"]` sends worker 2 through a local v2rayN proxy (browser and downloads; `http://`, `https://` or `socks5://`, DNS through the proxy too). A password in the URL is never printed.
- **Clearer log for each word**: one line per dictionary, then the recording and the outcome, each with a mark (✓ found / card added, – not in this dictionary, ✗ failed / left out, ♪ recording, » skipped) that the settings GUI also colours. Each result says where it came from: *looked up now*, *looked up just now by worker 2 (127.0.0.1:10808)*, *saved before this run* or *built from saved entries (no lookup)*; a missing Lexin recording is folded into the recording line.
- Turning workers off during a run (or *Lexin in other languages*) now closes their browsers, so the memory is freed; turned on again, a new browser starts within a few seconds.
- With parallel lookups the run (worker 1) no longer just waits when a helper is still busy with its word: it looks the next free word up itself meanwhile.
- Words left out of the deck (no dictionary has them) no longer get a text-to-speech recording.
- No pause (`runtime.word_delay_seconds`) after a word whose results were all saved already: no site was asked. Helper workers likewise.
- **Recordings of words not found** (Database page): finds the recordings made for words no dictionary has (before such words were left out) and deletes them after a confirmation. Recordings any saved result or Lexin entry still uses (word-form tables such as *har vasket* included) are kept; decks made earlier keep their own copies. Not available while a job runs.
- **Lexin in other languages** fetches base words only (*hus*, not *husene*): an inflected form shows its base word's entry, which is then found saved. About a third fewer lookups.
- Database page: **Lexin base words (each once)** in the word list export: every Lexin base word once, with the variants and languages it is saved in, ready to use as an input list.
- **Fastdic word forms from saved words**: Fastdic pages list a word's other forms (past tense, past participle, *-s*, *-ing*, plural, comparative, superlative). These are now indexed, so *ran*, *runs* or *running* is answered from the saved result of *run* (with an *Inflected form ran → run* line) when Fastdic cannot be reached, for that run only, without saving it. `sources.fastdic.offline_forms = true` answers such forms from saved words first, without asking Fastdic, and saves the answer. Results saved earlier are indexed on first use. Saved result keys are unchanged.
- **Oxford word forms**: *went*, *ran*, *mice* (pages that only say "past tense of go") show the entry they point to under a *went → go* line, and forms without a page of their own (*children*, *happier*, *ice cream*) are found through Oxford's search, only when the found entry lists the form. Numbered entries with no definitions of their own (*light* adverb: an idiom only) are skipped instead of reported, so such words are saved again. Like Fastdic, saved Oxford results index their forms (verb forms, plural, comparative, superlative): a form is answered from the saved word when Oxford cannot be reached, and `sources.oxford.offline_forms = true` does so without asking Oxford.
- A console that cannot show ✓ or ♪ shows `?` instead of stopping the run.
- A lookup that failed outside a run (Dictionary page, Lexin in other languages) no longer reports `'SourceContext' object has no attribute 'definitely_absent'` instead of the real error.
- Tested: 277 unit tests, `--check`, flash-cards tests; live Oxford and Fastdic lookups (run, went → go, children → child, running); live runs with 3 workers (two through a v2rayN SOCKS5 proxy), changing the worker count during a run; the not-found recordings tool on a real database (recordings used by word-form tables are kept).

## v5.16.0 — 2026-12-04

- **Database only** (`python main.py --database-only`, or the button next to Run): looks an Excel list up exactly like a run and saves every word in the dictionary database, but makes no deck or other files; only the run report (`*_database_report.pdf/.png`, marked *database only*) and the error list. Exercise rows are skipped.
- Dictionary page: the search box was hidden behind the dictionary picker (the picker took the whole width); it is back, with the picker beside it (below it on narrow screens).
- Dictionary page: a word Lexin finds that was not saved yet is also saved in the other Lexin languages (English, Persian, Ukrainian), in the background and text only, so the result shows at once.
- Dictionary page: **Lexin in every language** in the dictionary picker shows Lexin English, Persian and Ukrainian together, one section each (recordings are fetched once). The chosen dictionary is kept when the page is opened again (it fell back to *All dictionaries* before the list loaded).
- Dictionary page: a copy button next to the word copies it to the clipboard.
- **Lexin in other languages** stops after 10 failed words in a row (for example when the internet drops) instead of going through every word; failed words are never saved, so starting again fetches them.
- Tested: 245 unit tests, `--check`, flash-cards tests; live in the GUI: Dictionary search box and picker, Lexin in every language (hus), copy button, a new word (vaskemaskin) saved in all three Lexin languages, and a database-only run of a 3-word workbook (only the report was written).

## v5.15.0 — 2026-12-03

- **Lexin Persian and Ukrainian**: `sources.lexin.translation = "persian"` or `"ukrainian"` (Dictionaries page: *Translation language*) fills the Lexin field from Lexin Bokmål–Persian or Bokmål–Ukrainian instead of English (nynorsk too). The card structure is unchanged and a card holds one language; Persian is right-to-left. Each language is cached and indexed separately, so offline answers never mix languages; English results keep their keys.
- **Dictionary page**: choose the dictionary to search: those on in the settings, or any single one (Lexin English, Persian, Ukrainian, Bokmålsordboka, ...).
- **Lexin in other languages** (Database page) and `python main.py --fetch-lexin persian|ukrainian`: saves every word saved from Lexin (English) in that language too, text only (no recordings downloaded; the Norwegian ones are shared). Already saved words are skipped, so Stop and a later start go on where it stopped. **Fetch all offline answers again** refreshes each answer in its own language. The Database overview shows one row per Lexin language (Lexin · English, Lexin · Persian, …), each with its own **Recheck not found**.
- Tested: 241 unit tests, `--check`, flash-cards tests; live Lexin Persian and Ukrainian lookups (hus, gikk) and a short Persian fetch job in the GUI. Known limitation: the fetch job looks up one word per `word_delay`, so fetching all ~8,700 Lexin words takes hours (it can be stopped and resumed).

## v5.14.0 — 2026-12-02

- A word is also shown as a form of other words: `var` is an adjective and the past tense of *være* (and the imperative of *vare*), so the card shows all of them, each meaning once, with one *var → være* line per base word even when it has several entries (also on cards and in saved results, which are merged when shown). Lexin's first `form_entries` results are checked even when the word has its own entry, and saved entries add the base words Lexin's first results missed (added when a result is shown, so saved results are unchanged). `sources.lexin.also_forms = false` turns it off.
- Words no dictionary has are left out of the deck instead of becoming empty cards (only when every dictionary answered; after a timeout or error the card is kept as before) (`output.skip_not_found`, default `true`); the log, error file and run report list them, with a hint when a saved word differs only in å/æ/ø (`kjott` → *did you mean kjøtt?*). `kjott` and `unde` in the 2026-11-27 deck were such typos.
- A final `.` is removed before the lookup like `!` (`hus.` → *hus*); abbreviations keep their dots (`f.eks.`). A particle typed alone (`en`, `å`, `ei`, `et`) is looked up as itself.
- **Skip word** (next to Stop while a run is going): leaves the current word out and goes on with the next one; a slow lookup is left at its next step and nothing of that word is saved.
- New **Dictionary** page: look a word up like a dictionary website. Saved results are shown at once; anything else is looked up in the enabled dictionaries and saved. Without internet, Lexin answers from saved entries (the word and the words it is a form of); a typo gets *Did you mean*. Each result is shown on its own card with the word in large type; the speaker button plays the word's pronunciation and the ▶ buttons in Lexin's inflection tables play each form (sounds are served from the audio folder by a new `/media/` route of the GUI server, plain file names with sound or image extensions only). Result sheets follow the light/dark theme (the card style's night mode); the page is wider and centered, inflection tables are restyled with the looked-up form highlighted, and the word and its forms are marked in the Norwegian examples (on this page only; cards are unchanged). Recent searches are kept as chips, and *Also a form of* chips search the base words.
- Database page: **Open another…** / **Create new…** database file (for example a separate one for English words; changes `dictionary_cache.path`), and **Export word list** (this search, all saved words, only words found directly, or the form index; XLSX or CSV, with Word as the first column).
- Advanced page: **Export settings** / **Import settings…** (the imported file is checked like Save; the current one is kept as `config.backup-<date>.toml`). Excel input page: **Download template** (`Template.xlsx`, or the same five columns when it is missing).
- Database page: searching an inflected form also says, from the form index, which saved base word it belongs to (`gikk` → *gå*); click the base word to search it.
- Compatibility: backward-compatible minor release. Two optional settings, both on by default: `sources.lexin.also_forms` and `output.skip_not_found`. With the defaults, words no dictionary has are no longer exported as empty cards, and cards of words that are also forms of other words (`var`) gain those entries, with repeated *var → være* notes merged; re-imported notes may be reported as updated. Anki fields, model IDs, note GUIDs, the database layout and `app.api` are unchanged. The GUI server has a new `GET /media/<name>` route (plain sound or image file names from the audio and output media folders).
- Validation: full automated test suite on a clean copy of this commit, `python main.py --check`, `git diff --check` and the flash-cards tests. A code review of the whole change (9 findings, 7 fixed; a Dictionary lookup during a run and a Skip pressed between words are left as they are). In the browser on a copy of the real database: Dictionary results for `var` (vare and være, one note each), `gå` (45 table sounds and the headword sound play), offline and not-found states, Persian, light/dark and mobile layouts; word-list export, the template download, and a live run where Skip during a Lexin lookup worked and `kjott.` was left out with *did you mean kjøtt?*.

## v5.13.0 — 2026-11-27

- Fixed offline answers keeping only one meaning of a word with several (`gikk` showed one of the meanings of *gå*): meanings are now told apart by their text, not by Lexin's pronunciation id, which all meanings share; of copies with the same text the one with table audio is used. Checked against 1,869 saved online results: none lost a meaning, 237 gained meanings beyond Lexin's first three results. No offline answers had been saved yet.
- When Lexin answers but has no match and the saved entries know the word as an inflected form (`grip` → *gripe*, `tell` → *telle*, beyond Lexin's first results), the form index answers, marked offline (*Lexin had no match*), whatever `offline_forms` is. Never after a timeout or error.
- Added **Fetch all offline answers again** (Database page) and `python main.py --refresh-offline`: asks Lexin again for every answer built offline, one word at a time; Stop keeps the rest for later.
- Database guide: `documents` of an offline answer also say `"lexin_missed": true` when Lexin was asked first.
- Database page: tiles for stored entries and indexed word forms, and a **Word forms** box: type a word to see the base word of an inflected form (`gikk` → *gå*) or all saved forms of a base word (`hus`: *huset, husa, husene*).
- Compatibility: backward-compatible minor release. No configuration, CLI (one new option), database layout, Anki or `app.api` changes.
- Validation: full automated test suite on a clean copy of this commit, `python main.py --check`, `git diff --check` and the flash-cards tests. On the real database: **Fetch all offline answers again** asked Lexin for all 391 offline answers (389 found, 2 not in Lexin, 0 left offline); `grip` and `tell`, which Lexin's search does not match, were answered from the index as *gripe* and *telle*. The Word forms lookup is covered by the GUI tests.

## v5.12.0 — 2026-11-27

- Versions of an entry that differ only in Lexin's search marks (highlighted search word, read-aloud and matched-row marks; not styled on cards) are stored once; card HTML no longer contains those marks.
- Lexin entries are stored once and compressed: inflected forms (`gikk`, `gått`, `går`) share one copy of *gå* instead of each saving the whole entry, and the raw page HTML is compressed too. Cards get byte-for-byte the same HTML. New tables `entries`, `result_entries`, `entry_forms` and `entry_media`; a Lexin result's `content` now holds `<!--entry:ID-->` placeholders.
- Offline inflected forms: with `sources.lexin.offline_forms = true` (default) a form that was never looked up is built from saved entries via the inflection-table index, without opening Lexin, when the word is not itself a saved headword. Marked *Offline* on the Database page (new filter and badge); **Fetch again** / `--refresh-word` always ask Lexin.
- Added a database guide for other programs (a bot, a website): tables, how to expand Lexin results, inflected form → base word, audio, server notes. `docs/database.md` and `docs/database_fa.md`; `--upgrade-cache` also copies them next to the database.
- Settings GUI server: a refused request's body is now read before replying, which could otherwise reset the connection on Windows.
- Added **Upgrade storage** (Database page) and `python main.py --upgrade-cache`: backs up the database, converts results saved before this version, and compacts the file.
- Compatibility: backward-compatible minor release for configuration, CLI and Anki: `offline_forms` is optional (default `true`), Anki fields, model IDs, note GUIDs and `app.api` are unchanged. The **database layout changes** (`PRAGMA user_version` 3): new results use it automatically; run **Upgrade storage** or `--upgrade-cache` once to convert older results (a backup is made first). Do not open an upgraded database with an older version, which would show `<!--entry:…-->` placeholders. Card HTML no longer contains Lexin's invisible search marks; cards look the same, and re-imported notes may be reported as updated.
- Validation: full automated test suite on a clean copy of this commit (three consecutive runs), `python main.py --check`, `git diff --check` and the flash-cards tests. On a real 340 MB database: upgrade and merge in about 3 minutes in total, 340 → 213 MB, all 5,408 results identical to the backup apart from the search marks, `integrity_check` ok. Offline answers for 12 never-searched forms matched Lexin online in 10 cases; *dokumenter* missed *dokumentere* (not yet saved) and *passa* added the correct *passe*. The guide's example code was run against the real database.

## v5.11.2 — 2026-11-26

- Fixed Stop (and Ctrl+C) hanging when pressed while Lexin was loading a page, so nothing was saved and a second Stop ended the run with exit code 1. Stop now asks the run to finish its current step: it is checked before each word, dictionary and audio lookup, then finished words are saved as a `_partial` file. The GUI uses a stop file instead of a console signal, so the browser is not interrupted; jobs started without a stop file (projects that subclass `GuiApp`, such as flash-cards) still get Ctrl+Break. A second press still stops at once.
- Compatibility: patch release. No configuration, CLI options, cache, Anki or `app.api` changes. The run log now says "Stopped; saving completed and partial words." (was "Interrupted; ...").
- Validation: full automated test suite on a clean copy of this commit (new tests for the stop flag, the stop file, a run stopped between words, the GUI's two-press Stop and the signal fallback), `python main.py --check`, `git diff --check` and the flash-cards tests. Reproduced live on a copy of a real cache: Stop while Lexin was loading a page hung for over two minutes before the fix; afterwards both the GUI stop file and Ctrl+Break saved all partial outputs (including the report) in about 3 seconds.

## v5.11.1 — 2026-11-26

- `å`, `en`, `ei`, `et` and a final `!` no longer filter Lexin meanings: they are only removed before the lookup, so a card shows every meaning (`en skål`: the bowl and the toast) and never suggests a word is only a noun or only a verb. `å lese` now reuses the cached result of `lese`. After `å`, an a-infinitive shows its own results and the e-infinitive verb (`å kjøpa`: *kjøp* and *kjøpe*). Results saved by 5.10.0–5.11.0 for marked words (filtered by word class) are not reused; those words are looked up once more.
- The interface language picker shows a flag beside each language: the United States for English and Iran's lion-and-sun flag for فارسی. Flags are drawn inline (flag emoji do not display on Windows); the picker works with the keyboard (arrows, Enter, Escape).
- Compatibility: patch release. No configuration, CLI, database structure, Anki or `app.api` changes.
- Validation: full automated test suite on a clean copy of this commit, `python main.py --check`, `git diff --check` and the flash-cards tests. Live on a copy of a real cache: å lese, ei jul, et hus, ei bok, en bok and å gikk came from the cached results of the bare words; en skål showed both the bowl and the toast; å kjøpa showed *kjøp* and *kjøpe*. The flag picker was checked in the browser in English and Persian.

## v5.11.0 — 2026-11-26

- Settings GUI in Persian: every page, button, message, setting label and help text, right-to-left, with the Vazirmatn font from `fonts/`. Choose فارسی at the bottom of the side bar; the choice is remembered. Paths, codes, IDs, sizes and dates stay left-to-right. Persian text lives in `app/gui/strings_fa.py`.
- Compatibility: backward-compatible minor release. No configuration, CLI, cache, Anki or `app.api` changes; English stays the default interface language.
- Validation: full automated test suite on a clean copy of this commit (including a test that every English string and every setting has a Persian label with the same placeholders, and that the font route serves only the bundled Vazirmatn files), `python main.py --check`, `git diff --check` and the flash-cards tests. In the browser: Persian Excel input, Dictionaries and Database pages, right-to-left layout, Vazirmatn loaded, sizes and dates left-to-right. Known limitation: `main.py` log lines, validation errors and the PDF report stay English.

## v5.10.0 — 2026-11-26

- Words written with `å`, `en`, `ei`, `et` or a final `!` are looked up without them in every dictionary. In Lexin the marker selects the entry: `å` keeps verbs, `en`/`ei`/`et` keep nouns (preferring that gender), so `en skål` is the bowl, not *skål!*. After `å`, an a-infinitive is tried with -e (`å kjøpa` → *kjøpe*, indirect) instead of the noun form *kjøpa*. Previously such words got unrelated Lexin results rejected and were saved as "not found".
- Added `[cards.normal] show_markers` (default `true`): `false` shows only the word on the card front (`skål` for `en skål!`); text-to-speech then says the same. Note identity is unchanged.
- Compatibility: backward-compatible minor release. `show_markers` is optional (default `true`, the previous display); the database structure, Anki fields, note GUIDs and `app.api` are unchanged. Words written with a marker get a separate Lexin cache entry (bare word plus word class), so they are looked up once; plain words keep their cached results. `select_audio` has an optional `spoken` argument.
- Validation: full automated test suite on a clean copy of this commit, `python main.py --check`, `git diff --check` and the flash-cards tests. Live on a copy of a real cache: en skål (bowl only, not the interjection), skål! (both), ei jul, et spøkelse, et hus, ei bok, en bok, å lese (verbs only), å kjøpa / å kasta / å snakka (→ kjøpe / kaste / snakke, indirect); with `show_markers = false` the fronts showed the bare words and text-to-speech said them. Known limitation: an expression such as *en gang* ("once") is read as the noun *gang*.

## v5.9.1 — 2026-11-26

- Fixed every Lexin word being fetched and saved again after `sources.lexin.form_entries` was added to `config.toml` (5.8.0–5.9.0 put it in the cache key, contrary to the 5.8.0 notes). It no longer affects the key of found results; it only decides when a saved "not found" is checked again. Results saved by 5.8.0–5.9.0 are reused, so nothing is fetched twice.
- Compatibility: patch release. No configuration, CLI, database structure, Anki or `app.api` changes. Lexin results saved with different `entries` or `variant` settings remain separate, as before.
- Validation: full automated test suite on a clean copy of this commit (with a new test that `form_entries` never changes the key and that 5.8.0–5.9.0 rows are reused), `python main.py --check`, `git diff --check` and the flash-cards tests. On a copy of a real cache: bil, billett, dem and bestille (saved before 5.8.0 and again under 5.8.0 keys) and gikk, husene, brødre (indirect) all came from the cache with no network lookup.

## v5.9.0 — 2026-11-26

- Added a run report: `"report"` in `output.formats` writes `<output>_report.pdf` (summary, every word with each dictionary's result, issues and every setting) and `<output>_report.png` (the summary page).
- Results found through an inflected form are treated as indirect translations: the Database page has an **Indirect** filter, an `Indirect → gå` badge and separate counts; reports show them as ↪ with the base word.
- Fixed a needless "No headword pronunciation available" warning for every inflected form (Lexin's recording says the base word, so the next audio provider is used on purpose).
- The `gikk → gå` note on cards is now a centered box with an "Inflected form" label, in light and dark mode (CSS only; cached results need no refresh — rebuild and import the deck).
- The distributed `config.toml` now includes `"report"` in `output.formats`.
- Compatibility: backward-compatible minor release. `"report"` is optional and older configs remain valid; the database structure, Anki fields, model IDs, note GUIDs and `app.api` are unchanged. The card style gains `.lexin-form-note` rules only.
- Validation: full automated test suite on a clean copy of this commit (including an end-to-end PDF/PNG render), `python main.py --check` on a local workbook, `git diff --check` and the flash-cards tests. A real run of 15 inflected test words on a copy of a real cache: all found indirectly with the expected base words, status COMPLETED with no issues, report PDF (6 pages) and PNG checked visually. The note box was checked in light and dark mode in Chromium; not yet viewed in AnkiDroid.

## v5.8.0 — 2026-11-26

- Lexin finds inflected forms: without an exact headword, the first `sources.lexin.form_entries` results (default 3; `0` = off) are checked for the input in their inflection tables (*gikk → gå*, *husene → hus*, *bøker → bøk, bok*, *større → stor*). Matching entries get a short `gikk → gå` note; the headword recording is skipped for them, so pronunciation comes from the next audio provider. Exact headwords still win.
- "Not found" Lexin results saved before this, or with another `form_entries`, are checked again automatically; found results are kept.
- Database page: checkboxes with **Delete selected**, **Delete all matching** (current search and filters) and **Recheck all not found**.
- Compatibility: backward-compatible minor release. `sources.lexin.form_entries` is optional (default 3), so older configs remain valid; set it to `0` for the previous exact-only behavior. Found results in existing caches are reused; only saved "not found" Lexin results are checked again. Words found through a form show a `gikk → gå` line in the Lexin field (styled by a new `.lexin-form-note` rule in `Styles/cards.css`); Anki fields, model IDs, note GUIDs and `app.api` are unchanged.
- Validation: full automated test suite on a clean copy of this commit, `python main.py --check` on a local workbook, `git diff --check` and the flash-cards tests. Live on a copy of a real cache: gikk → gå, husene → hus, bøker → bøk and bok, barna → barn, større → stor; a made-up word stayed "not found". In the browser: Delete selected, Delete all matching with a search and status filter, Recheck all not found.

## v5.7.1 — 2026-11-26

- Fixed every remaining word failing with "Target page, context or browser has been closed" after the browser closed mid-run (computer sleep, Chromium crash). The browser and Playwright's driver are now restarted automatically, with `WARN  browser: closed unexpectedly; restarting it` in the log; after 5 restarts in one run, browser sources are skipped with a clear message.
- Compatibility: patch release. No configuration, CLI, cache, `app.api` or Anki changes.
- Validation: full automated test suite on a clean copy of this commit, `python main.py --check` on a local workbook, `git diff --check` and the flash-cards tests. Live: after closing the browser and after stopping Playwright's driver, the next page opened in a restarted browser, and a real Lexin lookup for *hus* succeeded after the browser was closed. A real Chromium crash (killed process) was not reproduced.

## v5.7.0 — 2026-11-26

- Words that Lexin definitely does not have (*Ingen treff*, or no exact headword among the inspected results) are saved as "not found" and skipped on later runs, without expiry. Timeouts and errors are never saved this way. The run log shows `CACHE not in lexin (saved earlier)`.
- Added `python main.py --refresh-word WORD [--source SOURCE]`: deletes one word's cached results and looks it up again now.
- Settings GUI: new **Database** page with cache statistics, word search with filters, saved-content preview, Fetch again, Delete, Compact file and "Recheck not found". Cache maintenance moved there from Advanced.
- Compatibility: backward-compatible minor release. No configuration changes are needed; the database structure is unchanged (a "not found" result is a result with empty content). Anki fields, model IDs, note GUIDs and `app.api` are unchanged; flash-cards also skips cached "not found" words. Existing caches keep working; words that were never saved because Lexin had no entry are checked once more and then remembered.
- Validation: full automated test suite on a clean copy of this commit, `python main.py --check` on a local workbook, `git diff --check` and the flash-cards tests. Live on a copy of a real cache: `--refresh-word` saved *xqzvbrt* (Ingen treff) and *husene* (no exact headword) as not found and found *hus* normally. In the browser: Database statistics, search and filters, content preview, Fetch again, Delete and Compact.

## v5.6.1 — 2026-11-26

- Fixed the settings GUI marking a worksheet name (for example `FINAL`) as invalid in **Worksheet** (`input.sheet`). Worksheet and **Input column** (`input.word_column`) now accept a name or a zero-based number in the GUI, as `config.toml` always allowed. Digits are saved as a position (`2` = third sheet); anything else is saved as a name.
- Compatibility: patch release. No configuration, CLI, `app.api` or Anki changes.
- Validation: full automated test suite on a clean copy of this commit, `python main.py --check` on a local workbook, `git diff --check`, the flash-cards tests, and in the browser: saving `FINAL` as the worksheet wrote `sheet = "FINAL"` with its comment kept.

## v5.6.0 — 2026-11-26

- Added a settings GUI: `python main.py --gui` opens a local browser page that edits `config.toml` in place (comments kept, validated with the same rules as `main.py`), reorders dictionaries, and has Check, Run and Stop buttons with a live log. Stop saves finished words like Ctrl+C. The interface is English; its text is in `app/gui/i18n.py` so other languages can be added later. New dependency: `tomlkit`. `app.api`, card output and the Anki schema are unchanged.
- Added optional `[anki.saved_decks]` (`"Deck name" = deck_id`) for switching between decks. Only `deck_name`/`deck_id` decide the output deck; each saved deck needs its own ID. The GUI shows the list as a deck picker with add and remove. Older configs without the list remain valid.
- Added `input.first_row` / `input.last_row`: read only an Excel row range (row numbers as shown in Excel; `0` = no limit). A reversed range or a range without words stops `--check` and the run with an error. Applied before `max_words` and random order.
- Settings GUI: **Browse…** opens the Windows file dialog for the workbook and style file; a refresh button rescans the folder and shows whether the file exists.
- Ctrl+Break on Windows now stops a run the same way as Ctrl+C (finished words are saved).
- Added `python main.py --clear-source-cache SOURCE`: removes every cached result of one dictionary (for example `images`), its unused database backups and `Cache/media` archive files, then compacts the database. Other dictionaries' cache, the `Audio`/`Images` folders and cards are unchanged.
- Compatibility: backward-compatible minor release. All new settings are optional, so older `config.toml` files remain valid; CLI behavior without the new options is unchanged. Anki fields, model IDs and note GUIDs are unchanged, and `app.api` (used by flash-cards) is unchanged. New dependency: `tomlkit` (run `python -m pip install -r requirements.txt`).
- Validation: full automated test suite on a clean copy of this commit, `python main.py --check` on a local workbook, `git diff --check`, and the flash-cards tests against this version. In the browser: saving keeps comments, dictionary reordering, deck switching/adding, Check and Run with live log, Stop saving a partial file, workbook found/missing indicator, row-range errors. `--clear-source-cache images` shrank a real cache from 74 MB to 26 MB. Known limitations: the Browse dialog uses Tk and was checked to open from the server thread, not clicked through in an automated test; after Stop, Playwright may print shutdown warnings in the log.

## v5.5.0 — 2026-11-24

- Packaging: added `pyproject.toml`, so other projects can install this repository (`pip install -e ../Meaning-Ankidroid`) and reuse its dictionaries, audio, images and cache instead of copying code. `python main.py` is unchanged.
- Added `app.api` (`API_VERSION = 1`): `load_settings`, `enabled_sources`, `read_input_words`, `Lookup` with `WordResult`/`SourceResult`, and `Lookup.images(term)` with `ImageResult` to search images for any term (such as an English meaning), `sanitize_html` (the Meaning-column HTML rules) and `excel_formatted_cells` (Excel cell formatting as HTML). Other modules remain internal.
- Added contract tests (`tests/test_contract.py`) that fail when a change would break projects using `app.api`: API names, signatures and result fields, Lexin card HTML structure (checked against a saved real entry), image result HTML and the config keys they use.
- `load_config(path, check_files=False)` skips the Excel/style file checks for library use; the default behavior is unchanged.
- The version now lives in `app.__version__`; `main.VERSION` still works.
- Added `"bing"` to `sources.images.priority`: full-size Bing Images results for "<word> clipart" with strict SafeSearch, credited to the source site. No license data; for personal study material only. Existing priorities are unchanged.
- Fixed words running together in Bokmålsordboka/Nynorskordboka alternative forms ("husahusene" → "husa, husene") and Dict.com headwords ("husn" → "hus n"). The sites draw these separators with CSS that cards do not include; they are now written into the text, also for cached results.
- Fixed Wikimedia Commons images failing with HTTP 403 ("Too many requests… robot policy"): Commons API and image requests now send a descriptive User-Agent instead of a generic browser one.
- Compatibility: backward-compatible minor release. No configuration, CLI or Anki schema changes; model IDs and note GUIDs are unchanged and older configs remain valid. Bokmålsordboka/Dict.com card text now includes the restored separators, so re-imported notes show "husa, husene" instead of "husahusene". `"bing"` is opt-in; default image priorities are unchanged.
- Validation: 137 automated tests (including the new API and contract tests) on a clean copy of this commit, `git diff --check`, and live runs: Bing images for bil/hus downloaded, shown in the HTML preview and bundled in an APKG, then reused from the cache on a second run without network image search; Lexin + Bokmålsordboka + Dict.com cards through the flash-cards project. `python main.py --check` with the default config and a local `Input.xlsx` (33 words, Lexin). Known limitations: Google Images answers automated searches with a CAPTCHA on many networks; Bing results are automatic and may need review.

## v5.4.0 — 2026-10-26

- Output files now start with the input workbook name: `<input>_<filename_prefix>_<date-time>`.
- Added `[audio.word]` to choose headword audio providers per input language (`lexin`, `fastdic`, `google_tts`); `[]` disables headword audio for that language. `nb`/`nn` use the `no` list and unlisted languages keep `audio.priority`, so older configs work unchanged.
- Added `sources.lexin.entries` (default 2, range 1–10): the first N Lexin results are checked and every exact headword match is kept. Pre-multiple-entry single-result caches are no longer reused at the default; affected words such as reise are fetched again once. Revision-2 caches remain valid.
- Added a VS Code recommendation for the Even Better TOML extension (colored, validated `config.toml`).
- Added `[meaning] html = true` to read the Meaning column as sanitized HTML (tables, http(s) links, line breaks, inline colors/fonts). Scripts, event handlers, iframes, unsafe links and resource-loading styles are removed. Default `false` keeps the existing Excel-formatting behavior.
- Compatibility: backward-compatible minor release. Anki fields, model IDs and note GUIDs are unchanged; older configs remain valid. New output filenames start with the input name, so scripts matching `words_*` need updating.
- Validation: 116 automated tests, `main.py --check` on the local workbook and `git diff --check`. Live runs: Lexin reise returned both exact entries with Lexin audio; English book used Fastdic audio; an HTML-meaning table and link rendered in the HTML preview and APKG built. Physical AnkiDroid rendering of HTML meanings was not verified.

## v5.3.0 — 2026-10-14

- Added a local SQLite dictionary cache with exact generated card HTML, original received entry HTML and byte-for-byte media backups. Successful results are reused by normalized word, source and effective options; fixed dictionaries do not depend on the selected input language. Missing media is restored from the database. Existing audio remains reusable and local caches are excluded from Git.
- Added `dictionary_cache.enabled/path/refresh` and `python main.py --clear-cache WORD [--source SOURCE]`. Per-word deletion removes every selected cache variant and related database media references while retaining local audio/image files. Optional archive failures do not discard valid card results; SVG images are supported, replay icons are excluded and corrupted media backups can be repaired by refetching.
- Lexin checks only the first two result entries on the initial page and keeps exact Norwegian headword matches, so homographs such as gift retain both definitions, examples and inflection tables. It never scans later entries or result pages. Existing single-entry caches remain usable; clear only the word that needs updating.
- Reduced Lexin table-audio delays by reusing previously downloaded gTTS fallback audio before requesting it again. With fallback enabled, the native service wait is limited to 1.5 seconds; after a failure, remaining uncached forms of that word use fallback without repeated waits. Cached original Lexin audio remains preferred.
- Added an optional fifth Excel column, Meaning, shown first on the back under the heading meaning for all card types. `[meaning] enabled = false` hides it. The Answer column retains its existing role and English Info remains last. Direct whole-cell/rich-text formatting is preserved for exercise fronts and personal meanings; gap markers work across formatted runs and unformatted portions inherit the Excel cell size.
- Added a portable font fallback and a real bundled Vazirmatn bold face, with its open-source license, for devices without Windows Excel fonts. The bold font is included in APKG. Moved supporting Python modules into app/ and automated tests into tests/; main.py remains the only application launcher.
- Included the reviewed blank Template.xlsx with Word, Type, Tag, Answer and Meaning headers, an Excel card-type dropdown and a quick-reference sheet. Its original workbook bytes and native validation are preserved. Copy it to Input.xlsx and fill rows below the headers; distributed config uses header = true, keeps every dictionary section, and leaves personal media destinations blank.
- Compatibility: this is a backward-compatible minor release. Published Anki field schemas, model IDs and note GUIDs remain unchanged, so no note migration is required. Older configs and one-/four-column workbooks remain accepted; keep existing deck/model IDs when upgrading and regenerate/import APKG to update card content and styling.
- Validation: 103 automated tests, configuration validation on the local 33-record input, template parsing across all five card types, checksum preservation, APKG/CSV/HTML checks and diff checks. Isolated live Lexin tests passed gift, hund and bil; measured fresh fetches improved from 6.5/10.4/9.4 seconds to 2.4/4.8/5.3 seconds, with repeat cache reads below 0.01 seconds. Desktop and mobile browser layouts loaded distinct regular/bold faces. Physical AnkiDroid rendering and legacy XLS rich-text rendering were not verified; exact font availability, phone zoom, conditional formatting and network/service behavior remain limitations.

## v5.2.0 — 2026-10-13

- Added optional Excel type/tags/answer columns with normal, type, sentence, gap and listen cards. Blank type preserves the one-column vocabulary workflow. Automatic editable type tags and optional random generation order.
- Added language-aware English instructions, per-type settings, Norwegian/Persian text direction, native spelling comparison and multi-blank exercises on one card with editable inputs and highlighted completed answers. Missing/invalid answers and unavailable listening audio are skipped and reported.
- Added Lexin Bokmål/Nynorsk/both selection in the existing Lexin field. Optional inflection-table audio uses compact manual replay buttons, a local cache and gTTS fallback; example audio is excluded.
- Added one shared Anki media destination for audio and images while keeping local originals. Legacy audio.copy_to configurations remain accepted. Distributed config leaves the personal media destination blank and retains every dictionary section.
- Fixed Norwegian audio variant/cache selection, Nynorsk gTTS fallback, note-specific typing direction, multiline typing validation and exercise audio reporting/delays. Empty checks now fail when every row is invalid.
- CSV exports include an Anki import companion for vocabulary-only and mixed decks, with the same GUIDs as APKG. Install the matching models via APKG before CSV import; CSV does not contain templates or media.
- Compatibility: existing V5 vocabulary fields/model/GUIDs are unchanged. Four additive exercise models use stable independent IDs; no migration or major-version bump is required. Keep deck/model IDs fixed after import.
- Validation: 61 automated tests, configuration validation and diff checks. Live public hus passed Bokmål with all five table pronunciations and Nynorsk with headword audio. Local browser checks cover LTR/RTL layout; native Anki Preview intentionally omits the type comparison box. Real AnkiDroid review was not tested. External dictionary availability and network budgets still apply.

## v5.1.0 — 2026-10-09

- Added an optional per-word/source network budget (`runtime.source_timeout_seconds`, default 30; 0 disables). Share remaining time across requests, browser waits and translation retry delays; hide expired source results and continue with other sources. Individual request timeout (`runtime.timeout_seconds`) also defaults to 30 seconds. Audio requests use the individual request timeout separately.
- Wait for Ordbøkene hydration before toggling inflection, and use the remaining budget for table waits. Surface component warnings immediately even when source content succeeds.
- Live `spise` and `hus` passed Lexin/Bokmålsordboka/Dict.com with a five-second budget; `spise` inflection completed in about 1.7 seconds.
- Validation: 39 automated tests, configuration check and live budget/inflection checks. Anki schema and note identity are unchanged from v5.0.0. Time limits govern network operations; cleanup/local work may add time. Google rate limits and Faraazin DNS availability remain external limitations.

## v5.0.0 — 2026-10-09

- Added separate Bokmålsordboka and Nynorskordboka sources, enabled for Norwegian input. Expand inflection tables for every exact entry; retain bold/italic emphasis, homograph entries, senses and set phrases. Tables scroll horizontally on narrow screens.
- Final validation: 36 automated tests, configuration validation and live `hus`, `bok`, `lese` in both new dictionaries with no source/export errors. Verified all six dictionary results, noun/verb/participle tables, bold text, Anki database integrity and final fields, and mobile layout. Existing Oxford and image live checks are described below. Google Translate rate limits and Faraazin DNS availability remain external limitations.
- The final V5 model adds Oxford and both Ordbøkene fields. Defaults use model `1559328451` and deck `2059400451`; do not reuse V3/V4 IDs or the draft V5 model `1559328450`. Import into a new deck; review history is not automatically migrated.

- Restored vocabulary images with configurable Google/Commons fallback, including inline Google images, local PNG media, per-provider diagnostics and Commons attribution. Live `book`, `cat`, `apple` downloaded three images each through Commons after Google returned no results.

- Follow Oxford's same-headword entry links to include every available part of speech, deduplicating entries and excluding compounds. Handle nested single-sense definitions. Live verification: `book` (noun/verb), `round` (five parts of speech), `fast` (four); all output formats completed without issues.

- Added an English-only Oxford Learner's Dictionary source using direct HTML, exact headword validation, main definitions and a configurable number of examples per definition. Oxford pronunciation is not requested; existing Fastdic/Google TTS priority remains unchanged.
- Anki schema migration: a new Oxford field requires a new default model (`1559328451`) and deck (`2059400451`). Do not reuse V4 model IDs. Existing V4 decks are preserved; review history is not migrated automatically. Source toggles and ordering remain stable within the new model.
- Validation: live `book`, `house`, `eat` with Oxford, Fastdic and Cambridge; all five formats completed without errors and Fastdic audio was downloaded for each word. Automated coverage includes exact headword rejection, example limits and exclusion of audio/site controls.

## v4.0.2 — 2026-10-09

- Added readable per-word source statuses, elapsed times, audio status and a final console report with source totals, issues and output paths.
- Preserved available rows after unexpected runtime/audio errors and reported output-directory, autosave and error-report write failures without discarding successful exports.
- Captured Lexin search/audio errors in the structured report, bounded Chromium launch timeout, and fixed browser/session cleanup after setup failures.
- Preserved Fastdic example direction, rejected empty sanitized definitions, validated finite timing values and SQLite-compatible Anki IDs, and created optional audio-copy directories.
- Validation: 30 automated tests, configuration validation and live checks of six words. Norwegian Lexin/Dict.com and English Fastdic/Cambridge/Dict.com returned content; all five output formats completed, both Anki databases passed integrity checks and all six freshly downloaded MP3s were bundled.
- Known limitations: Google Translate returned HTTP 429; Faraazin failed DNS resolution. Dict.com uses the English–Norwegian pair even for English input; it does not provide English–Persian translations. No Oxford/Merriam-Webster adapter is included in this release.

## v4.0.1 — 2026-10-09

- Removed obsolete launchers (`main_script.py` and `main_script(word_by_word).py`), unused V3 styles and screenshots, and archived/extra-language README files. Keep `main.py` as the single entry point and English/Persian as the maintained README languages.
- Preserved all Excel workbooks and the active V4 configuration, dictionaries, styles and tests.
- Added a release policy: lowercase `vMAJOR.MINOR.PATCH` tags, matching runtime versions and GitHub releases, immutable published tags and release notes with validation/limitations. Historical tags remain unchanged.
- Faraazin was enabled for `house`, `book` and `eat`. Both its bare and `www` domains failed DNS resolution from this environment; other sources and all output formats completed. Geographic blocking is not confirmed.
- Validation: 21 automated tests, configuration check, and checksum verification of every pre-existing Excel workbook.

## V4.0 — 2026-10-09

Unified application for English and Norwegian. One `config.toml` controls input workbook/sheet/column, language, source toggles/order, audio priority/cache, deck/model identity, output formats, shared styling and the English Info footer. Run `main.py`.

- Replaced duplicated entry-point logic with a validated, import-safe pipeline and a source registry. Previous entry filenames delegate to V4.
- Removed the obsolete Selenium scraper module; browser-based adapters now use lazy Playwright pages. No ChromeDriver or `.env` media configuration is needed.
- Kept the current V3.6N card appearance in `Styles/cards.css` for every language and dictionary. The English Info block is always last.
- Built a fixed unified Anki schema and stable word-based note GUIDs. Source toggles, order and new audio do not change note identity. Defaults use a new V4 model/deck, without automatic migration from V3.
- Export selected Excel, CSV, Anki, playable HTML and JSON outputs. Bundle only referenced media/font. Support cached pronunciation, source-specific failures, bounded network timeouts/retries, recovery CSV and Ctrl+C partial exports.
- Added source adapters for the former English dictionaries to the same catalog; incompatible sources are skipped by input language. Google Translate source/target are configurable.
- Added 16 V4 integration tests alongside five Lexin tests: Excel selection, Unicode duplicates, config validation, stable schema/GUIDs, source order, output selection, media inclusion, failure isolation, interruption recovery, audio fallback, language-specific caching, dictionary routing and clean English definitions.
- Live-tested three Norwegian words (`bok`, `hus`, `spise`) with Lexin/Dict.com and three English words (`house`, `book`, `eat`) with Fastdic/Dict.com/Cambridge, generating all five output formats. Google Translate returned HTTP 429 in both runs; other results and audio were saved successfully. Other optional source adapters are not all live-verified.

نسخهٔ ۴ یک نسخهٔ اصلی مشترک است: تنظیمات در `config.toml` و اجرا از `main.py`. استایل فعلی حفظ شده، Info انگلیسی پایین همه است، سورس‌ها از کانفیگ کنترل می‌شوند و مدل جدید Anki هویت کارت‌ها را با تغییر سورس و صوت ثابت نگه می‌دارد. مدل و دک نسخهٔ ۳ خودکار مهاجرت نمی‌کنند.

## V3.6N — 2026-10-09

Norwegian edition on the `Norwegian-to-English` branch, following `V3.5N`.

### Changes

- Added Lexin Bokmål–English as the first section on the card back, before Google Translate and Dict.com.
- Select the first exact headword from the displayed Lexin results, preserving Norwegian letters and rejecting unrelated search matches. Keep its complete definitions, inflection tables, examples, idioms and compounds.
- Download the selected headword's Lexin pronunciation and use it on the front. Fall back to Google TTS if the entry or audio is unavailable; avoid a broken sound reference if both fail. Inflection and compound pronunciation files are not downloaded.
- Include the downloaded MP3 in the Anki package. Local audio generation works without `ADDRESS`; copying to the configured Anki media folder remains optional.
- Style Lexin consistently with existing cards, including dark mode and horizontal scrolling for inflection tables on mobile.
- Repair Dict.com extraction for its current HTML structure and use `engelsk-norsk`. Keep the requested entry's translations and phrases while excluding advertisements and full-text search hits.
- Append the Lexin Anki field to retain existing field positions and model/deck IDs.

### Validation

- Five automated tests cover headword normalization, entry cleanup, invalid audio responses, fallback selection and safe filenames.
- Ten live Lexin searches: nine exact entries and their audio were retrieved; Lexin reported no exact entry for `etterpåklok`, so approximate matches were rejected.
- Verified `bok` desktop/mobile previews and Anki package fields, front sound reference and bundled audio.
- Simulated a Lexin speech outage: the definition remained available and a real Google TTS fallback MP3 was generated.
- Tested the repaired Dict.com scraper on `hus`, `bok` and `spise`.

### Known limitations

- Google Translate can reject requests with rate-limit/server errors; its section is empty when translation fails. This release does not fix that service error.
- Dictionary extraction depends on the sites' current markup and availability. Lexin chooses the first exact entry on the displayed results page; additional homonym entries are not combined.
- Lexin and Google pronunciation are synthesized speech. No audio is downloaded for inflections, compounds or examples.

### توضیحات فارسی

نسخهٔ `V3.6N` نسخهٔ جدید شاخهٔ نروژی است. Lexin با معنی، جدول صرف، مثال‌ها و ترکیب‌های همان مدخل دقیق، بالاتر از ترجمهٔ گوگل و Dict.com نمایش داده می‌شود. صوت خودِ سرواژه از Lexin دانلود و روی فرانت قرار می‌گیرد؛ اگر دریافت نشود Google TTS جایگزین می‌شود. صوت صرف‌ها و ترکیب‌ها دانلود نمی‌شود. ساختار جدید Dict.com نیز پشتیبانی شده و با سه کلمه تست شده است. خطای محدودیت درخواست ترجمهٔ گوگل همچنان ممکن است رخ دهد.
