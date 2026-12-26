"""Offline transcript summaries, timestamped evidence and cache reuse."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'core'))

from transcript_summary import VERSION, ensure_summary


class SummaryTest(unittest.TestCase):
    def test_llm_summary_is_saved_and_reused(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root)
            lines = [
                'Иван Петров представляет проект модернизации центра обработки данных',
                'Новые системы охлаждения сократят расходы на электроэнергию',
                'Проверку резервного питания проведут перед началом работ',
            ]
            stamps = [f'[00:00:0{i}]' for i in range(len(lines))]
            timed = '\n'.join(f'{stamp} {text}' for stamp, text in zip(stamps, lines))
            (p / 'transcript.clean.md').write_text('\n'.join(lines), encoding='utf-8')
            (p / 'transcript-timed.txt').write_text(timed, encoding='utf-8')
            notes = '\n'.join(f'- «{line}»' for line in lines)
            brief = '- [00:00:00] Проект модернизации центра обработки данных.'
            topics = '\n'.join(f'- {stamp} «{line}»' for stamp, line in zip(stamps, lines))
            generate = Mock(side_effect=[notes, brief, topics])
            generate.model_info = None
            first = ensure_summary(p, 'ЦОД', 'https://example.test/video', generate)
            self.assertEqual(first['version'], VERSION)
            self.assertEqual(first['method'], 'hierarchical-llm')
            self.assertEqual(generate.call_count, 3)
            self.assertIn(brief, (p / first['path']).read_text(encoding='utf-8'))
            self.assertIn(topics, (p / first['topics_path']).read_text(encoding='utf-8'))
            second = ensure_summary(p, 'ЦОД', 'https://example.test/video', generate)
            self.assertTrue(second['cached'])
            self.assertEqual(generate.call_count, 3)

    def test_local_fallback_is_honest(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root)
            text = 'Ролик объясняет, как работает резервирование систем питания в серверной.'
            (p / 'transcript.clean.md').write_text(text, encoding='utf-8')
            out = ensure_summary(p, 'Резервирование')
            self.assertEqual(out['method'], 'local-extractive-fallback')
            self.assertIn(text, (p / out['path']).read_text(encoding='utf-8'))
            self.assertIn('Локальная выборка', (p / out['topics_path']).read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
