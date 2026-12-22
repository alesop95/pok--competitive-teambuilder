"""Build Markdown sections for the configured research collections."""
from __future__ import annotations

import json
from pathlib import Path
import re
from urllib.parse import quote


def label(value):
    return re.sub(r'[\[\]<>`*]', '', ' '.join(str(value).split())).strip()


def link(title, href):
    return '[' + label(title) + '](' + quote(href, safe='/:%#?=&,') + ')'


def table(rows):
    lines = ['::: schede']
    for i, row in enumerate(rows):
        if i:
            lines.append('---')
        lines.extend(f'{name}: {value}' for name, value in row.items())
    return lines + [':::', '']


def sections(groups):
    """The document renderer supports a section and one nested heading level."""
    def render(group, level, parents):
        title = label(group['title'])
        breadcrumb = ' / '.join([*parents, title])
        lines = ['#' * level + ' ' + breadcrumb, '']
        if group.get('intro'):
            lines += [group['intro'], '']
        if group.get('rows'):
            lines += table(group['rows'])
        for child in group.get('children', []):
            lines += render(child, 3, [*parents, title] if level == 3 else [])
        return lines

    return [line for group in groups for line in render(group, 2, [])]


def collections(root, declarations, page_for):
    """Discover only declared folders. Keep normal first-level index entries separate."""
    root = root.resolve()

    def children(path, visible_title):
        rows, nested = [], []
        for directory in sorted(path.iterdir(), key=lambda p: p.name.casefold()):
            if not directory.is_dir() or directory.is_symlink() or directory.name.startswith(('.', '_')):
                continue
            manifest = directory/'ricerca.json'
            if manifest.is_file():
                config = json.loads(manifest.read_text(encoding='utf-8-sig'))
                target = page_for(directory, config)
                if target.is_symlink() or not target.resolve().is_relative_to(root):
                    raise ValueError(f'Pagina della ricerca non accessibile: {directory.name}')
                title = config.get('titolo') or directory.name
                if target.suffix.lower() == '.html' and target.is_file():
                    href = target.resolve().relative_to(root).as_posix()
                    rows.append({'Ricerca': link(title, href),
                                 'Avanzamento': label(str(config.get('stato', '')).replace('_', ' ')) or 'Da consultare'})
                else:
                    rows.append({'Ricerca': label(title), 'Avanzamento': 'Pagina da generare'})
            else:
                group = children(directory, directory.name.replace('-', ' '))
                if group['rows'] or group['children']:
                    nested.append(group)
        return {'title': visible_title, 'rows': rows, 'children': nested}

    result, roots = [], set()
    for item in declarations:
        raw = Path(item['cartella'])
        path = (root/raw).resolve()
        if raw.is_absolute() or raw == Path('.') or '..' in raw.parts or not path.is_relative_to(root) or not path.is_dir():
            raise ValueError('Cartella dichiarata fuori dalle ricerche o assente')
        if (path/'ricerca.json').is_file():
            raise ValueError('La raccolta deve contenere i fascicoli, non essere un fascicolo')
        if any(path.is_relative_to(previous) or previous.is_relative_to(path) for previous in roots):
            raise ValueError('Raccolte di ricerca sovrapposte')
        roots.add(path)
        result.append(children(path, item['titolo']))
    return result
