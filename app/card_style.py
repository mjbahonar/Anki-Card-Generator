"""Card styles: a CSS file of Styles/ (style.file). One built on another starts with @import "cards.css"; Anki cannot
follow such a line to a local file, so the named file's text is put in its place."""
import re
from pathlib import Path

IMPORT = re.compile(r'''@import\s+(?:url\()?["']([\w. -]+\.css)["']\)?\s*;''')
NAME = re.compile(r'/\*\s*Style:\s*([^\r\n*]+?)\s*(?:\*/|[\r\n])')


def read_style(path, _seen=()):
    """The style's whole CSS text."""
    path = Path(path).resolve()
    text = path.read_text(encoding='utf-8')
    return IMPORT.sub(lambda m: '' if path.parent / m[1] in (*_seen, path) else read_style(path.parent / m[1], (*_seen, path)), text)


def style_name(path):
    """"Colours" for a file that starts with /* Style: Colours; else the file's name."""
    path = Path(path)
    try:
        with path.open(encoding='utf-8') as stream:
            found = NAME.search(stream.read(500))
    except (OSError, UnicodeError):
        found = None
    return found[1] if found else path.name


def export_styles(folder):
    """Write every style of the folder whole, to paste into Anki (Cards > Styling), as For Anki/<name>.css."""
    target = Path(folder) / 'For Anki'
    target.mkdir(exist_ok=True)
    written = []
    for path in sorted(Path(folder).glob('*.css')):
        name = re.sub(r'[<>:"/\\|?*]', '_', style_name(path).removesuffix('.css')) + '.css'
        (target / name).write_text(read_style(path), encoding='utf-8', newline='\n')
        written.append(target / name)
    return written
