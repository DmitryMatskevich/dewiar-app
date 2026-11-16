"""No live state: list polling must not parse full archives on every request."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'core'))
from songs.store import SongStore
from songs.instrumental import InstrumentalManager


class CardCacheTests(unittest.TestCase):
    def test_read_once_and_invalidate_after_atomic_external_write(self):
        with tempfile.TemporaryDirectory() as temp:
            store=SongStore(Path(temp));row=store.create('Первая')
            with patch.object(store,'_read',wraps=store._read) as read:
                store.list(compact=True);store.list(compact=True)
                self.assertEqual(read.call_count,0)
                path=store._path(row['song_id']);row['title']='Вторая'
                row = SongStore(Path(temp)).patch(row['song_id'], {'title':'Вторая'})
                self.assertEqual(store.list(compact=True)[0]['title'],'Вторая')
                self.assertEqual(read.call_count,0)
            listed=store.list(compact=True);listed[0]['audio']['path']='mutation'
            self.assertEqual(store.list(compact=True)[0]['audio']['path'],'')
            store.patch(row['song_id'],{'title':'Третья'},row['revision'])
            self.assertEqual(store.list(compact=True)[0]['title'],'Третья')
            path.unlink()
            self.assertEqual(store.list(compact=True),[])

    def test_cold_list_search_and_playback_use_only_index(self):
        with tempfile.TemporaryDirectory() as temp:
            store = SongStore(Path(temp))
            row = store.create('ТЕСТ')
            sid = row['song_id']
            store.patch(sid, {'phrases': [{'text': 'уникальные слова', 'words': []}],
                              'analysis_runs': [{'payload': 'x' * 5_000_000}]})
            fresh = SongStore(Path(temp))
            with patch.object(fresh, '_read', side_effect=AssertionError('Archive read')):
                self.assertEqual(len(fresh.list(compact=True, lyrics_query='уникальные')), 1)
                self.assertEqual(fresh.card(sid)['title'], 'ТЕСТ')
                InstrumentalManager(Path(temp), fresh, lambda *a, **k: None)
            self.assertLess((Path(temp)/sid/'card.json').stat().st_size, 10000)

    def test_missing_index_is_repaired_only_on_selected_get(self):
        with tempfile.TemporaryDirectory() as temp:
            store = SongStore(Path(temp)); row = store.create('ТЕСТ')
            (Path(temp)/row['song_id']/'card.json').unlink()
            fresh = SongStore(Path(temp))
            with patch.object(fresh, '_read', side_effect=AssertionError('Archive read')):
                self.assertEqual(fresh.list(compact=True)[0]['song_id'], row['song_id'])
            fresh.get(row['song_id'])
            self.assertEqual(fresh.list(compact=True)[0]['title'], 'ТЕСТ')

    def test_instrumental_summary_never_reads_full_song(self):
        with tempfile.TemporaryDirectory() as temp:
            store=SongStore(Path(temp));row=store.create('Тест')
            with patch.object(InstrumentalManager,'recover'):
                manager=InstrumentalManager(Path(temp),store,lambda *a,**k:None)
            with patch.object(store,'get',side_effect=AssertionError('Full archive read')):
                self.assertEqual(manager.summary(row['song_id'])['state'],'absent')
                with self.assertRaises(ValueError):manager.summary('../escape')
                with self.assertRaises(ValueError):manager.summary('a'*32)


if __name__=='__main__':unittest.main()
