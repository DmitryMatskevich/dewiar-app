"""Explicit one-time metadata migration; never called by application startup."""
import argparse
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'core'))
from songs.store import SongStore


def rebuild(root):
    store = SongStore(root)
    updated = skipped = 0
    for path in sorted(root.glob('*/song.json')):
        signature = store._signature(path)
        try:
            saved = json.loads(path.with_name('card.json').read_text())
            if isinstance(saved, dict) and saved.get('version') == 2 and saved.get('source') == signature:
                skipped += 1
                continue
        except (OSError, ValueError):
            pass
        row = store._read(path.parent.name)
        if not row:
            raise ValueError(f'Invalid song record: {path}')
        # A live writer can replace the record during migration. Do not label
        # obsolete metadata as current; retry on the next explicit invocation.
        if store._signature(path) != signature:
            raise RuntimeError(f'Song changed while indexing: {path.parent.name}')
        store._save_card(path, row)
        updated += 1
    print(json.dumps({'updated': updated, 'unchanged': skipped}))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    rebuild(parser.parse_args().root)
