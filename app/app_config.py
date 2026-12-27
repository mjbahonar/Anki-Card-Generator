"""Load and validate the single user-facing configuration file."""

from dataclasses import dataclass
from pathlib import Path
import re
import math
import tomllib

LEXIN_TRANSLATIONS = ('english', 'persian', 'ukrainian')  # Kept in step with app.lexin_scraper.


# Fastdic card parts (app.card_parts.FASTDIC_PARTS): true shows the part in cards.
FASTDIC_OPTIONS = ('word_family', 'english', 'collocations', 'phrasal_verbs', 'idioms', 'english_only')


class ConfigError(ValueError):
    pass


DEFAULT_DATABASE = 'Cache/dictionaries.sqlite3'


def database_audio_dir(audio_directory, database_path):
    """Recordings of one database: <audio.directory>/<database file name without extension>.
    Each database keeps its own folder, so a database and its recordings can be moved together."""
    return Path(audio_directory) / Path(database_path or DEFAULT_DATABASE).stem


@dataclass(frozen=True)
class Config:
    path: Path
    data: dict

    def section(self, name):
        return self.data[name]

    def resolve(self, value):
        path = Path(value).expanduser()
        return path.resolve() if path.is_absolute() else (self.path.parent / path).resolve()

    def audio_dir(self):
        """The open database's audio folder (database_audio_dir)."""
        return database_audio_dir(self.resolve(self.section('audio')['directory']),
                                  self.data.get('dictionary_cache', {}).get('path'))


def load_config(path, check_files=True):
    """Validate config.toml. check_files=False skips the Excel/style file checks for library use."""
    from app.sources import SOURCE_SPECS

    path = Path(path).resolve()
    try:
        with path.open('rb') as stream:
            data = tomllib.load(stream)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ConfigError(f'Cannot read {path}: {exc}') from exc
    # Accept old audio.copy_to configurations without requiring the legacy key in new files.
    if isinstance(data.get('audio'), dict):
        data['audio'].setdefault('copy_to', '')
    media = data.get('media', {})
    if (not isinstance(media, dict) or set(media) - {'anki_directory', 'copy'}
            or not isinstance(media.get('anki_directory', ''), str) or type(media.get('copy', True)) is not bool):
        raise ConfigError('media.anki_directory must be a path string and media.copy true or false')
    required = {
        'language': ['source', 'translation_target'],
        'input': ['file', 'sheet', 'header', 'word_column', 'deduplicate', 'max_words'],
        'output': ['directory', 'formats', 'filename_prefix', 'autosave_every'],
        'anki': ['deck_name', 'deck_id', 'model_id'], 'style': ['file'],
        'audio': ['enabled', 'priority', 'directory', 'copy_to', 'cache', 'english_accent'],
        'runtime': ['timeout_seconds', 'translation_attempts', 'retry_delay_seconds',
                    'word_delay_seconds', 'keep_awake', 'headless'],
        'info': ['enabled', 'title', 'text', 'link_text', 'url'], 'sources': [],
    }
    for section, keys in required.items():
        if not isinstance(data.get(section), dict):
            raise ConfigError(f'Missing [{section}] section')
        for key in keys:
            if key not in data[section]:
                raise ConfigError(f'Missing {section}.{key}')
        optional = ({'source_timeout_seconds', 'parallel_lookups', 'worker_proxies', 'random_delay',
                     'rate_limit_wait_minutes', 'rate_limit_wait_seconds', 'rate_limit_retries', 'lookahead', 'browser'} if section == 'runtime' else
                    {'order', 'first_row', 'last_row', 'mark_last_row'} if section == 'input' else {'word'} if section == 'audio' else
                    {'saved_decks', 'tags', 'show_tags', 'subdecks', 'subdeck_tags', 'compact_decks'} if section == 'anki' else {'skip_not_found'} if section == 'output' else set())
        if section != 'sources' and set(data[section]) - set(keys) - optional:
            raise ConfigError(f'Unknown setting in [{section}]: {set(data[section]) - set(keys) - optional}')
    if type(data['input'].get('mark_last_row', False)) is not bool:
        raise ConfigError('input.mark_last_row must be true or false: colour the last row a run did in the workbook')
    if not isinstance(data['runtime'].get('browser', ''), str):
        raise ConfigError('runtime.browser must be "" (the downloaded Chromium), chrome, msedge or the path of a browser')
    if type(data['output'].get('skip_not_found', True)) is not bool:
        raise ConfigError('output.skip_not_found must be true or false')
    cache = data.setdefault('dictionary_cache', {'enabled': True, 'path': 'Cache/dictionaries.sqlite3', 'refresh': False})
    if (not isinstance(cache, dict) or set(cache) - {'enabled', 'path', 'refresh'}
            or type(cache.get('enabled', True)) is not bool or type(cache.get('refresh', False)) is not bool
            or not isinstance(cache.get('path', 'Cache/dictionaries.sqlite3'), str)
            or not cache.get('path', 'Cache/dictionaries.sqlite3').strip()):
        raise ConfigError('dictionary_cache requires enabled/refresh booleans and a non-empty path')
    meaning = data.setdefault('meaning', {'enabled': True})
    if (not isinstance(meaning, dict) or set(meaning) - {'enabled', 'html', 'title'}
            or not isinstance(meaning.get('title', ''), str)
            or type(meaning.get('enabled', True)) is not bool or type(meaning.get('html', False)) is not bool):
        raise ConfigError('meaning.enabled and meaning.html must be true or false, and meaning.title text')
    monitor = data.setdefault('monitor', {})  # Worker tests and Telegram reports in the GUI (app.gui.monitor).
    if not isinstance(monitor, dict) or set(monitor) - {'test_every_minutes', 'report_every_minutes',
                                                        'telegram_chat_id', 'telegram_proxy'}:
        raise ConfigError('[monitor] supports test_every_minutes, report_every_minutes, telegram_chat_id and telegram_proxy')
    for key in ('test_every_minutes', 'report_every_minutes'):
        value = monitor.get(key, 0)
        if type(value) is not int or not 0 <= value <= 1440:
            raise ConfigError(f'monitor.{key} must be a whole number of minutes from 0 to 1440 (0 = off)')
    for key in ('telegram_chat_id', 'telegram_proxy'):
        if not isinstance(monitor.get(key, ''), str):
            raise ConfigError(f'monitor.{key} must be text')
    proxy = monitor.get('telegram_proxy', '').strip()
    if proxy and not proxy.lower().startswith(('http://', 'https://', 'socks5://')):
        raise ConfigError('monitor.telegram_proxy must be "" or http://, https:// or socks5://host:port')
    unknown = set(data) - set(required) - {'practice', 'cards', 'media', 'dictionary_cache', 'meaning', 'monitor'}
    if unknown:
        raise ConfigError(f'Unknown configuration section: {unknown}')
    from app.exercises import validate_cards
    validate_cards(data)
    if data['input'].get('order', 'excel') not in ('excel', 'random'):
        raise ConfigError('input.order must be excel or random')
    for section, keys in {
        'input': ['header', 'deduplicate'], 'audio': ['enabled', 'cache'],
        'runtime': ['keep_awake', 'headless'], 'info': ['enabled'],
    }.items():
        for key in keys:
            if type(data[section][key]) is not bool:
                raise ConfigError(f'{section}.{key} must be true or false')
    for section, keys in {
        'language': ['source', 'translation_target'], 'input': ['file'],
        'output': ['directory', 'filename_prefix'], 'anki': ['deck_name'], 'style': ['file'],
        'audio': ['directory', 'copy_to', 'english_accent'],
        'info': ['title', 'text', 'link_text', 'url'],
    }.items():
        for key in keys:
            value = data[section][key]
            if not isinstance(value, str) or (not value.strip() and key != 'copy_to'):
                raise ConfigError(f'{section}.{key} must be a non-empty string')
    for section, key, minimum in [('input', 'max_words', 0), ('output', 'autosave_every', 0),
                                  ('anki', 'deck_id', 1), ('anki', 'model_id', 1),
                                  ('runtime', 'translation_attempts', 1)]:
        value = data[section][key]
        if type(value) is not int or value < minimum:
            raise ConfigError(f'{section}.{key} must be an integer >= {minimum}')
        if section == 'anki' and value > 2**63 - 1:
            raise ConfigError(f'anki.{key} exceeds the supported SQLite integer range')
    from app.parallel import MAX_WORKERS
    parallel = data['runtime'].get('parallel_lookups', 1)
    if type(parallel) is not int or not 1 <= parallel <= MAX_WORKERS:
        raise ConfigError(f'runtime.parallel_lookups must be 1 to {MAX_WORKERS} (1 = one word at a time)')
    proxies = data['runtime'].get('worker_proxies', [])
    if (not isinstance(proxies, list) or len(proxies) > MAX_WORKERS or not all(isinstance(p, str) for p in proxies)
            or any(p.strip() and not p.strip().lower().startswith(('http://', 'https://', 'socks5://')) for p in proxies)):
        raise ConfigError(f'runtime.worker_proxies must be a list of up to {MAX_WORKERS} proxy URLs, one per worker: "" for a direct '
                          'connection, or http://host:port, https://host:port or socks5://host:port')
    # Optional Excel row range (row numbers as shown in Excel); 0 = no limit on that side.
    first_row, last_row = data['input'].get('first_row', 0), data['input'].get('last_row', 0)
    for key, value in (('first_row', first_row), ('last_row', last_row)):
        if type(value) is not int or value < 0:
            raise ConfigError(f'input.{key} must be a whole number >= 0 (0 = no limit)')
    if first_row and last_row and last_row < first_row:
        raise ConfigError(f'input.last_row ({last_row}) is before input.first_row ({first_row})')
    if not isinstance(data['anki'].get('tags', ''), str):
        raise ConfigError('anki.tags must be text: tags for every card of the deck, with commas between them')
    if type(data['anki'].get('show_tags', False)) is not bool:
        raise ConfigError("anki.show_tags must be true or false: a card's tags at the bottom of its back")
    if type(data['anki'].get('subdecks', False)) is not bool:
        raise ConfigError('anki.subdecks must be true or false: a subdeck for each tag')
    if not isinstance(data['anki'].get('subdeck_tags', ''), str):
        raise ConfigError('anki.subdeck_tags must be text: the tags that make a subdeck, with commas between them')
    compact = data['anki'].get('compact_decks', [])
    if not isinstance(compact, list) or any(type(deck) is not int or not 1 <= deck <= 2**63 - 1 for deck in compact):
        raise ConfigError('anki.compact_decks must be a list of deck IDs, such as [2059400452]')
    # Optional list of decks to switch between (name = deck_id); only deck_name/deck_id are used for output.
    saved = data['anki'].get('saved_decks', {})
    if not isinstance(saved, dict) or any(not name.strip() or type(deck) is not int or not 1 <= deck <= 2**63 - 1
                                          for name, deck in saved.items()):
        raise ConfigError('anki.saved_decks must map deck names to integer deck IDs >= 1')
    if len(set(saved.values())) != len(saved):
        raise ConfigError('anki.saved_decks: every saved deck needs its own deck_id')
    for key in ['timeout_seconds', 'retry_delay_seconds', 'word_delay_seconds']:
        value = data['runtime'][key]
        if type(value) not in (int, float) or not math.isfinite(value) or value < (1 if key == 'timeout_seconds' else 0):
            raise ConfigError(f'runtime.{key} must be a valid non-negative number (timeout >= 1)')
    limit = data['runtime'].get('source_timeout_seconds', 30)
    if type(limit) not in (int, float) or not math.isfinite(limit) or limit < 0:
        raise ConfigError('runtime.source_timeout_seconds must be finite and >= 0 (0 disables the source budget)')
    runtime = data['runtime']
    if type(runtime.get('random_delay', False)) is not bool:
        raise ConfigError('runtime.random_delay must be true or false')
    for key, most in (('rate_limit_wait_minutes', 30), ('rate_limit_wait_seconds', 1800)):  # seconds: v5.19.0
        wait = runtime.get(key, 0)
        if type(wait) not in (int, float) or not math.isfinite(wait) or not 0 <= wait <= most:
            raise ConfigError(f'runtime.{key} must be a number from 0 to {most} (0: no wait after HTTP 429)')
    from app.parallel import LOOKAHEAD, MAX_LOOKAHEAD
    lookahead = runtime.get('lookahead', LOOKAHEAD)
    if type(lookahead) is not int or not 1 <= lookahead <= MAX_LOOKAHEAD:
        raise ConfigError(f'runtime.lookahead must be a whole number from 1 to {MAX_LOOKAHEAD}')
    retries = runtime.get('rate_limit_retries', 3)
    if type(retries) is not int or not 0 <= retries <= 10:
        raise ConfigError('runtime.rate_limit_retries must be a whole number from 0 to 10')
    for key in ['sheet', 'word_column']:
        value = data['input'][key]
        if not ((type(value) is int and value >= 0) or (isinstance(value, str) and value.strip())):
            raise ConfigError(f'input.{key} must be a name or a zero-based index')
    if isinstance(data['input']['word_column'], str) and not data['input']['header']:
        raise ConfigError('A named word_column requires input.header = true')
    formats = data['output']['formats']
    if not isinstance(formats, list) or not formats or any(f not in ['xlsx', 'csv', 'apkg', 'html', 'json', 'report'] for f in formats):
        raise ConfigError('output.formats must contain xlsx, csv, apkg, html, json and/or report')
    if not re.fullmatch(r'[A-Za-z0-9_-]+', data['output']['filename_prefix']):
        raise ConfigError('output.filename_prefix may contain letters, digits, underscores and hyphens')
    for key in ['source', 'translation_target']:
        data['language'][key] = data['language'][key].lower()
        if not re.fullmatch(r'[a-z]{2,3}(?:-[A-Za-z]{2,4})?', data['language'][key]):
            raise ConfigError(f'language.{key} must be a language code such as no, en or fa')
    if data['audio']['english_accent'] not in ['us', 'uk']:
        raise ConfigError('audio.english_accent must be us or uk')
    from app.anki_exporter import COMPACT_MODEL_ID
    from app.exercises import KINDS
    base = data.get('practice', {}).get('model_id_base', 1559328500)
    if compact and (data['anki']['model_id'] == COMPACT_MODEL_ID or type(base) is int and base <= COMPACT_MODEL_ID < base + len(KINDS) - 1):
        raise ConfigError(f'anki.compact_decks: the compact note type needs ID {COMPACT_MODEL_ID} for itself; '
                          'change anki.model_id or practice.model_id_base')
    if data['anki']['model_id'] in [1559328410, 1559328412, 1559328440, 1559328450]:
        raise ConfigError('The final V5 schema needs a new model_id (1559328451); do not reuse V3/V4/draft V5 IDs.')
    priority = data['audio']['priority']
    if not isinstance(priority, list) or any(item not in ['lexin', 'fastdic', 'oxford', 'cambridge', 'google_tts'] for item in priority):
        raise ConfigError('audio.priority supports lexin, fastdic, oxford, cambridge and google_tts')
    word = data['audio'].get('word', {})
    if not isinstance(word, dict):
        raise ConfigError('[audio.word] must map language codes to provider lists')
    for code, providers in word.items():
        if not re.fullmatch(r'[a-z]{2,3}(?:-[A-Za-z]{2,4})?', code):
            raise ConfigError(f'audio.word.{code} must be a lowercase language code such as no or en')
        if not isinstance(providers, list) or any(item not in ['lexin', 'fastdic', 'oxford', 'cambridge', 'google_tts'] for item in providers):
            raise ConfigError(f'audio.word.{code} supports lexin, fastdic, oxford, cambridge and google_tts; [] disables')
    if data['audio']['enabled'] and not priority and not word:
        raise ConfigError('audio.priority must not be empty when audio is enabled')
    if not data['info']['url'].startswith(('https://', 'http://')):
        raise ConfigError('info.url must be an http(s) URL')
    for name, settings in data['sources'].items():
        if name not in SOURCE_SPECS:
            raise ConfigError(f'Unknown source: {name}. Available: {", ".join(SOURCE_SPECS)}')
        if not isinstance(settings, dict) or type(settings.get('enabled')) is not bool:
            raise ConfigError(f'sources.{name}.enabled must be true or false')
        allowed = ({'enabled', 'variant', 'table_audio', 'entries', 'form_entries', 'offline_forms', 'also_forms', 'translation'} if name == 'lexin' else
                   {'enabled', 'count', 'priority'} if name == 'images' else
                   {'enabled', 'examples_per_definition', 'offline_forms', *FASTDIC_OPTIONS} if name == 'fastdic' else
                   {'enabled', 'examples_per_definition', 'offline_forms'} if name == 'oxford' else
                   {'enabled', 'examples_per_definition'} if name == 'cambridge' else {'enabled'})
        if set(settings) - allowed:
            raise ConfigError(f'Unknown option in sources.{name}')
        if name == 'lexin' and settings.get('variant', 'bokmal') not in ('bokmal', 'nynorsk', 'both'):
            raise ConfigError('sources.lexin.variant must be bokmal, nynorsk or both')
        if name == 'lexin' and settings.get('translation', 'english') not in LEXIN_TRANSLATIONS:
            raise ConfigError('sources.lexin.translation must be ' + ', '.join(LEXIN_TRANSLATIONS))
        if name == 'lexin' and type(settings.get('table_audio', False)) is not bool:
            raise ConfigError('sources.lexin.table_audio must be true or false')
        for option in ('offline_forms', 'also_forms'):
            if name == 'lexin' and type(settings.get(option, True)) is not bool:
                raise ConfigError(f'sources.lexin.{option} must be true or false')
        if name in ('fastdic', 'oxford') and type(settings.get('offline_forms', False)) is not bool:
            raise ConfigError(f'sources.{name}.offline_forms must be true or false')
        for option in FASTDIC_OPTIONS if name == 'fastdic' else ():
            if type(settings.get(option, True)) is not bool:
                raise ConfigError(f'sources.fastdic.{option} must be true or false')
        if name == 'lexin' and (type(settings.get('form_entries', 3)) is not int
                                or not 0 <= settings.get('form_entries', 3) <= 10):
            raise ConfigError('sources.lexin.form_entries must be a whole number from 0 to 10 (0 = off)')
        if name == 'lexin' and (type(settings.get('entries', 2)) is not int or not 1 <= settings.get('entries', 2) <= 10):
            raise ConfigError('sources.lexin.entries must be between 1 and 10')
        if name == 'images' and (type(settings.get('count', 3)) is not int or not 1 <= settings.get('count', 3) <= 10):
            raise ConfigError('sources.images.count must be between 1 and 10')
        if name == 'images':
            priority = settings.get('priority', ['google', 'commons'])
            if not isinstance(priority, list) or not priority or any(p not in ['google', 'commons', 'bing'] for p in priority):
                raise ConfigError('sources.images.priority must contain google, commons and/or bing')
        if name in ['fastdic', 'cambridge', 'oxford'] and (type(settings.get('examples_per_definition', 3)) is not int
                                                 or settings.get('examples_per_definition', 3) < 0):
            raise ConfigError(f'sources.{name}.examples_per_definition must be an integer >= 0')
    config = Config(path, data)
    if not check_files:
        return config
    if not config.resolve(data['input']['file']).is_file():
        raise ConfigError(f'Input file not found: {config.resolve(data["input"]["file"])}')
    if not config.resolve(data['style']['file']).is_file():
        raise ConfigError(f'Style file not found: {config.resolve(data["style"]["file"])}')
    if config.resolve(data['input']['file']).suffix.lower() not in ['.xlsx', '.xlsm', '.xls', '.txt']:
        raise ConfigError('input.file must be an Excel workbook (.xlsx, .xlsm or .xls) or a text file (.txt, one word per line)')
    return config
