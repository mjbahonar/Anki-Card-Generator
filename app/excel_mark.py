"""The last row a run did, coloured in the input workbook (input.mark_last_row), and finding it again.

openpyxl drops what it does not know when it saves a workbook (some data validation, new Excel features), so the colour
is written straight into the workbook's XML: one fill, the cell formats that use it and the cells of that one row.
Everything else is copied as it is. The new file is read back and compared before it takes the old one's place."""
import os
import re
import tempfile
import warnings
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

# Only these exact greens count, so rows coloured by hand are not taken for a mark. They look the same; a run takes the
# one the row above does not have. A row Excel coloured like the one above it (a row inserted there) is thus no mark.
COLOURS = ('FF8CE0B4', 'FF8CE0B5')
FORMATS = ('.xlsx', '.xlsm')
RELATION = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id'


class MarkError(ValueError):
    """The workbook cannot be marked or read; the message says why."""


def _workbook(path):
    from openpyxl import load_workbook
    if Path(path).suffix.lower() not in FORMATS:
        raise MarkError('only .xlsx and .xlsm workbooks can be marked')
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')  # "Data Validation extension is not supported": nothing is saved with it.
        return load_workbook(path, read_only=True, data_only=True)


def _sheet(book, sheet):
    """The worksheet pandas reads for input.sheet: by position or by name."""
    try:
        return book.worksheets[sheet] if type(sheet) is int else book[sheet]
    except (IndexError, KeyError):
        raise MarkError(f'the workbook has no sheet {sheet!r}') from None


def _word_index(rows, column, header):
    if type(column) is int:
        return column
    names = [str(value) for value in rows[0]] if rows and header else []
    if column not in names:
        raise MarkError(f'the sheet has no column {column!r}')
    return names.index(column)


def _text(value):
    return '' if value is None else str(value).strip()


def _sheet_file(archive, title):
    """The name of a worksheet's file inside the workbook."""
    book = ET.fromstring(archive.read('xl/workbook.xml'))
    target = next((node.get(RELATION) for node in book.iter() if node.tag.endswith('}sheet') and node.get('name') == title), None)
    for node in ET.fromstring(archive.read('xl/_rels/workbook.xml.rels')):
        if target and node.get('Id') == target:
            name = node.get('Target')
            return name.lstrip('/') if name.startswith('/') else 'xl/' + name
    raise MarkError('the sheet was not found in the workbook')


def _counted(styles, tag, added):
    """styles with added at the end of the list tag, and how many items the list had."""
    found = re.search(rf'<{tag}\b[^>]*>(.*?)</{tag}>', styles, re.S)
    if not found:
        raise MarkError('its cell formats are written in a way this program does not know')
    item = 'fill' if tag == 'fills' else 'xf'
    count = len(re.findall(rf'<{item}\b', found[1]))
    opening = re.sub(r'\bcount="\d+"', f'count="{count + added.count("<" + item + " ") + added.count("<" + item + ">")}"',
                     found[0][:found[0].index('>') + 1])
    return styles[:found.start()] + opening + found[1] + added + f'</{tag}>' + styles[found.end():], count


def _colour_formats(styles, used, colour):
    """styles with a coloured copy of each cell format in used, and {format: its coloured copy}."""
    styles, fill = _counted(styles, 'fills', '<fill><patternFill patternType="solid"><fgColor rgb="' + colour
                            + '"/><bgColor indexed="64"/></patternFill></fill>')
    body = re.search(r'<cellXfs\b[^>]*>(.*?)</cellXfs>', styles, re.S)
    formats = re.findall(r'<xf\b(?:[^>]*/>|[^>]*>.*?</xf>)', body[1], re.S) if body else []
    copies, numbers = [], {}
    for number in sorted(used):
        if number >= len(formats):
            raise MarkError('its cell formats are written in a way this program does not know')
        opening = re.match(r'<xf\b[^>]*?(/?)>', formats[number])
        attributes = re.sub(r'\s(?:fillId|applyFill)="[^"]*"', '', opening[0][3:len(opening[0]) - 1 - len(opening[1])])
        numbers[number] = len(formats) + len(copies)
        copies.append(f'<xf{attributes} fillId="{fill}" applyFill="1"{opening[1]}>' + formats[number][opening.end():])
    return _counted(styles, 'cellXfs', ''.join(copies))[0], numbers


def _column_number(letters):
    number = 0
    for letter in letters:
        number = number * 26 + ord(letter) - 64
    return number


def _column_letters(number):
    letters = ''
    while number:
        number, rest = divmod(number - 1, 26)
        letters = chr(65 + rest) + letters
    return letters


def _colour_row(sheet, styles, row, colour):
    """(sheet, styles) with every cell of the row, from its first to its last one, coloured."""
    found = re.search(rf'(<row\b[^>]*?\sr="{row}"[^>]*?(?<!/)>)(.*?)(</row>)', sheet, re.S)
    cells = re.findall(r'<c\b(?:[^>]*/>|[^>]*>.*?</c>)', found[2], re.S) if found else []
    placed = {}
    for cell in cells:
        place = re.search(rf'^<c\b[^>]*?\sr="([A-Z]+){row}"', cell)
        if not place:
            raise MarkError(f'row {row} is written in a way this program does not know')
        placed[_column_number(place[1])] = cell
    if not placed or ''.join(cells) != found[2].strip():
        raise MarkError(f'row {row} is written in a way this program does not know')
    for number in range(min(placed), max(placed)):  # Empty cells between the others, so the colour has no holes.
        placed.setdefault(number, f'<c r="{_column_letters(number)}{row}"/>')

    def style(cell):
        given = re.search(r'\ss="(\d+)"', cell[:cell.index('>')])
        return int(given[1]) if given else 0
    styles, numbers = _colour_formats(styles, {style(cell) for cell in placed.values()}, colour)
    out = []
    for _, cell in sorted(placed.items()):
        end = cell.index('>')
        opening = re.sub(r'\ss="\d+"', '', cell[:end])
        slash = '/' if opening.endswith('/') else ''
        out.append(opening[:len(opening) - len(slash)] + f' s="{numbers[style(cell)]}"' + slash + cell[end:])
    return sheet[:found.start(2)] + ''.join(out) + sheet[found.end(2):], styles


def _marked_rows(sheet):
    """{row number: its mark's colour}, in order."""
    found = {}
    for number, cells in enumerate(sheet.iter_rows(), 1):
        for cell in cells:
            fill = getattr(cell, 'fill', None)
            if fill is not None and fill.fill_type == 'solid' and fill.fgColor.type == 'rgb' and fill.fgColor.rgb in COLOURS:
                found[number] = fill.fgColor.rgb
                break
    return found


def _values(path):
    book = _workbook(path)
    try:
        return {sheet.title: [tuple(row) for row in sheet.iter_rows(values_only=True)] for sheet in book.worksheets}
    finally:
        book.close()


def mark_row(path, sheet, column, header, row, word):
    """Colour this row. word: what the run read there; a workbook changed meanwhile is left alone."""
    path = Path(path)
    book = _workbook(path)
    try:
        title = _sheet(book, sheet).title
        above = _marked_rows(book[title]).get(row - 1)
    finally:
        book.close()
    colour = COLOURS[above == COLOURS[0]]
    before = _values(path)
    rows = before[title]
    index = _word_index(rows, column, header)
    if row > len(rows) or index >= len(rows[row - 1]) or _text(rows[row - 1][index]) != _text(word):
        raise MarkError(f'row {row} no longer has "{word}"; the workbook was changed during the run')
    handle, name = tempfile.mkstemp(prefix='~marking-', suffix=path.suffix, dir=path.parent)
    os.close(handle)
    temporary = Path(name)
    try:
        with zipfile.ZipFile(path) as source, zipfile.ZipFile(temporary, 'w') as target:
            target.comment = source.comment
            place = _sheet_file(source, title)
            content, styles = _colour_row(source.read(place).decode('utf-8-sig'), source.read('xl/styles.xml').decode('utf-8-sig'),
                                         row, colour)
            changed = {place: content, 'xl/styles.xml': styles}
            for item in source.infolist():
                data = changed[item.filename].encode('utf-8') if item.filename in changed else source.read(item)
                target.writestr(item, data, compress_type=item.compress_type)
        book = _workbook(temporary)
        try:
            marked = _marked_rows(_sheet(book, sheet)).get(row) == colour
        finally:
            book.close()
        if not marked or _values(temporary) != before:
            raise MarkError('the marked copy did not read back the same, so the workbook was left as it was')
        os.replace(temporary, path)  # Windows refuses this while Excel has the workbook open.
    except PermissionError:
        raise MarkError('the workbook is open in Excel or read-only') from None
    except (KeyError, UnicodeDecodeError, zipfile.BadZipFile, ET.ParseError) as exc:
        raise MarkError(f'the workbook cannot be read: {exc}') from None
    finally:
        temporary.unlink(missing_ok=True)


def sheet_words(path, sheet, column, header):
    """The word column as text, one item for each row."""
    if Path(path).suffix.lower() in FORMATS:
        book = _workbook(path)
        try:
            rows = [tuple(row) for row in _sheet(book, sheet).iter_rows(values_only=True)]
        finally:
            book.close()
    else:  # .xls
        import pandas as pd
        rows = list(pd.read_excel(path, sheet_name=sheet, header=None, dtype=object, keep_default_na=False).itertuples(index=False))
    index = _word_index(rows, column, header)
    return [_text(row[index]) if index < len(row) else '' for row in rows]


def after_row(words, row, last_row=0):
    """{'row', 'word', 'after': words below the row (up to last_row when that is below it), 'next': the row of the first
    of them}; row 0: nothing is done yet."""
    if not row:
        return {'row': 0, 'word': '', 'after': 0, 'next': 0}
    below = [number for number, word in enumerate(words[row:], row + 1) if word]
    after = sum(number <= last_row for number in below) if below and last_row >= below[0] else len(below)
    return {'row': row, 'word': words[row - 1], 'after': after, 'next': below[0] if below else 0}


def last_mark(path, sheet, column, header, last_row=0):
    """after_row for the last row a run coloured in the sheet."""
    book = _workbook(path)
    try:
        marked = _marked_rows(_sheet(book, sheet))
    finally:
        book.close()
    if not marked:
        return after_row([], 0)
    row = max(marked)
    while marked.get(row - 1) == marked[row]:  # Copied from the row above, not marked by a run.
        row -= 1
    return after_row(sheet_words(path, sheet, column, header), row, last_row)
