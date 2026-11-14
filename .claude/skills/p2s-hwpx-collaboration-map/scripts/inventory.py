"""Read-only HWPX object/cell inventory. Python standard library only."""
import argparse
import hashlib
import json
import re
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

KINDS = {'tbl', 'pic', 'rect', 'ellipse', 'polygon', 'line', 'curve', 'arc',
         'connectLine', 'container', 'ole', 'chart', 'video', 'textart'}


def local(tag):
    return tag.rsplit('}', 1)[-1]


def children(node, tag):
    return [c for c in node if local(c.tag) == tag]


def direct_text(node):
    """Text of a paragraph, excluding nested objects and their paragraphs."""
    out = []
    def walk(e):
        tag = local(e.tag)
        if tag in KINDS:
            return
        if tag == 't':
            out.append(e.text or '')
            for c in e:
                out.append('\n' if local(c.tag) == 'lineBreak' else ' ')
                out.append(c.tail or '')
            return
        for c in e:
            walk(c)
    walk(node)
    return ''.join(out)


def inspect(path):
    path = Path(path)
    objects = []
    with ZipFile(path) as z:
        manifest = ET.fromstring(z.read('Contents/content.hpf'))
        assets = {e.get('id'): e.get('href') for e in manifest.iter()
                  if local(e.tag) == 'item'}
        parts = sorted(name for name in z.namelist()
                       if re.fullmatch(r'Contents/(section\d+|masterpage[^/]*)\.xml', name))
        for part in parts:
            root = ET.fromstring(z.read(part))
            counters = Counter()
            def visit(node, xpath, parent_table=None, parent_object=None):
                kind = local(node.tag)
                current_table, current_object = parent_table, parent_object
                if kind in KINDS:
                    counters[kind] += 1
                    key = f'{part}#{kind}:{counters[kind]}'
                    record = {'key': key, 'part': part, 'kind': kind,
                              'ordinal': counters[kind], 'id': node.get('id'),
                              'xpath': xpath, 'parent_table': parent_table,
                              'parent_object': parent_object,
                              'text': ' | '.join(''.join(t.itertext()) for t in node.iter()
                                                 if local(t.tag) == 't'),
                              'assets': []}
                    # Only assets owned by this object, not assets of nested objects.
                    def own_assets(e):
                        if e is not node and local(e.tag) in KINDS:
                            return
                        for k, v in e.attrib.items():
                            if 'binaryItem' in k:
                                record['assets'].append({'ref': v, 'href': assets.get(v)})
                        for c in e:
                            own_assets(c)
                    own_assets(node)
                    if kind == 'tbl':
                        record['grid'] = [int(node.get('rowCnt', 0)), int(node.get('colCnt', 0))]
                        record['cells'] = []
                        for tr in children(node, 'tr'):
                            for visible, tc in enumerate(children(tr, 'tc'), 1):
                                addr = children(tc, 'cellAddr')[0]
                                span = children(tc, 'cellSpan')[0]
                                paragraphs = []
                                for sub in children(tc, 'subList'):
                                    for p in children(sub, 'p'):
                                        paragraphs.append({'id': p.get('id'), 'text': direct_text(p),
                                                           'paraPrIDRef': p.get('paraPrIDRef')})
                                record['cells'].append({
                                    'row': int(addr.get('rowAddr')) + 1,
                                    'col': int(addr.get('colAddr')) + 1,
                                    'row_span': int(span.get('rowSpan')),
                                    'col_span': int(span.get('colSpan')),
                                    'visible_cell': visible,
                                    'text': '\n'.join(p['text'] for p in paragraphs),
                                    'paragraphs': paragraphs})
                        current_table = key
                    objects.append(record)
                    current_object = key
                indices = Counter()
                for child in node:
                    tag = local(child.tag)
                    indices[tag] += 1
                    visit(child, f'{xpath}/{tag}[{indices[tag]}]', current_table, current_object)
            visit(root, '/' + local(root.tag) + '[1]')
    return {'source': str(path), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
            'coordinate_system': 'row/col are 1-based underlying grid; visible_cell counts stored cells in this row, excluding cells spanning from above',
            'counts': dict(Counter(o['kind'] for o in objects)), 'objects': objects}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('hwpx', type=Path)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if args.output and args.output.resolve() == args.hwpx.resolve():
        parser.error('Output must differ from the input HWPX')
    data = json.dumps(inspect(args.hwpx), ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(data + '\n', encoding='utf-8')
    else:
        print(data)
