"""One-time move of a shared audio folder into one subfolder per database (python main.py --split-audio).

Before 5.20 every database shared Audio/. Now each database uses Audio/<database file name> (see
app.app_config.database_audio_dir). This moves the loose recordings in Audio/ to the database they belong to:

1. A database that names the file (headword sound, saved result or Lexin entry media) gets it.
2. Otherwise the language in the file name decides (google_tts_no_..., fastdic_us_en_..., lexin_no_...),
   when exactly one database is in that language. Old Fastdic names (fastdic_Word_us.mp3, word_pronunciation.mp3)
   are English.
3. A file named by several databases is copied to each; anything unclaimed or open in another program
   stays where it is, so running it again later finishes the job.

Nothing is overwritten and nothing in the databases changes."""

import re
import shutil
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path

from app.app_config import database_audio_dir

NAMED = re.compile(r'^(?:google_tts|google|lexin_table|lexin|fastdic_us|fastdic_uk|oxford_us|oxford_uk|cambridge_us|cambridge_uk)_([a-z]{2,3})_', re.IGNORECASE)
MP3 = re.compile(r'''[^\s"'<>/\\:\[\]=]+\.mp3''', re.IGNORECASE)


def file_language(name):
    """'no', 'en', ... from a recording's file name, or '' when the name does not say."""
    match = NAMED.match(name)
    if match:
        language = match[1].lower()
        return 'no' if language in ('nb', 'nn') else language
    lower = name.lower()
    if lower.startswith('fastdic_') or lower.endswith('_pronunciation.mp3'):
        return 'en'
    return ''


def database_files(path):
    """(recordings the database names, its language): 'no' when Lexin has most results, otherwise 'en'."""
    from app.dictionary_cache import unpack
    names = set()
    with closing(sqlite3.connect(f'{path.resolve().as_uri()}?mode=ro', uri=True)) as db:
        sources = Counter(dict(db.execute('SELECT source, COUNT(*) FROM results GROUP BY source')))
        for (sound,) in db.execute("SELECT sound FROM results WHERE sound != ''"):
            names.update(MP3.findall(sound))
        for table in ('result_media', 'entry_media'):
            names.update(name for name, in db.execute(f'SELECT filename FROM {table}'))  # Archived page audio too.
        for (html,) in db.execute('SELECT html FROM entries'):  # Table pronunciations; stored compressed.
            if html:
                names.update(MP3.findall(unpack(html)))
    lexin = sources.get('lexin', 0)
    return names, 'no' if lexin and lexin * 2 >= sum(sources.values()) else 'en'


def find_databases(config):
    """The configured database and the other databases next to it (backups named *.before-* excluded)."""
    current = config.resolve(config.data.get('dictionary_cache', {}).get('path') or 'Cache/dictionaries.sqlite3')
    found = {current} if current.is_file() else set()
    if current.parent.is_dir():
        found.update(p.resolve() for p in current.parent.glob('*.sqlite3') if '.before-' not in p.name)
    return sorted(found)


def split_audio(config, dry_run=False, log=print):
    """Move Audio/*.mp3 into Audio/<database>/. Returns {'moved', 'copied', 'kept', 'skipped', 'per_database'}."""
    base = config.resolve(config.section('audio')['directory'])
    databases = find_databases(config)
    if not databases:
        raise FileNotFoundError('No database found next to ' + str(config.data['dictionary_cache']['path']))
    loose = sorted(p for p in base.glob('*') if p.is_file() and p.suffix.lower() == '.mp3') if base.is_dir() else []
    log(f'{len(loose)} recordings in {base}')
    info = {}
    for path in databases:
        names, language = database_files(path)
        info[path] = (names, language, database_audio_dir(base, path))
        log(f'  {path.name}: language {language}, names {len(names)} recordings -> {info[path][2]}')
    by_language = {}
    for path, (_, language, _) in info.items():
        by_language.setdefault(language, []).append(path)
    moved = copied = skipped = 0
    locked = []
    kept = Counter()
    per_database = Counter()
    for file in loose:
        owners = [path for path, (names, _, _) in info.items() if file.name in names]
        if not owners:
            same = by_language.get(file_language(file.name), [])
            owners = same if len(same) == 1 else []
        if not owners:
            kept[file_language(file.name) or 'unknown'] += 1
            continue
        targets = [info[path][2] / file.name for path in owners]
        if any(target.exists() for target in targets):
            skipped += 1
            continue
        if not dry_run:
            try:
                for target in targets[1:]:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(file, target)
                targets[0].parent.mkdir(parents=True, exist_ok=True)
                file.replace(targets[0])
            except OSError:  # Open in a player, the settings window or a virus scanner: try again later.
                for target in targets[1:]:
                    target.unlink(missing_ok=True)
                locked.append(file.name)
                continue
        for path in owners:
            per_database[path.name] += 1
        moved += 1
        copied += len(targets) - 1
    verb = 'Would move' if dry_run else 'Moved'
    log(f'{verb} {moved} recordings ({copied} extra copies for files several databases use).')
    for name, count in sorted(per_database.items()):
        log(f'  {name}: {count}')
    if skipped:
        log(f'{skipped} left in place: a file with the same name is already in the database folder.')
    if locked:
        log(f'{len(locked)} could not be moved because another program has them open (for example '
            f'{locked[0]}); close it and run --split-audio again.')
    if kept:
        log(f'{sum(kept.values())} left in place (no database claims them): '
            + ', '.join(f'{language} {count}' for language, count in kept.most_common()))
    return {'moved': moved, 'copied': copied, 'skipped': skipped, 'locked': locked, 'kept': dict(kept),
            'per_database': dict(per_database)}
