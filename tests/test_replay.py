import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPLAY = Path(__file__).resolve().parent.parent / 'variants/default/replay/replay.py'


def call(number, model, read, write):
    usage = {'input_tokens': 10, 'output_tokens': 100, 'cache_read_input_tokens': read, 'cache_creation_input_tokens': write}
    return {'type': 'assistant', 'timestamp': f'2026-01-01T10:0{number}:00Z', 'effort': 'medium',
            'message': {'id': f'msg_{number}', 'model': model, 'usage': usage}}


class ReplayTest(unittest.TestCase):
    def run_replay(self, rows):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, 's.jsonl').write_text('\n'.join(json.dumps(r) for r in rows), encoding='utf-8')
            env = {**os.environ, 'MODEL_ROUTER_TRANSCRIPTS': str(Path(tmp, '*.jsonl'))}
            env.pop('MODEL_ROUTER_PRICES', None)
            result = subprocess.run([sys.executable, str(REPLAY), '--since', '2026-01-01T00:00'],
                                    capture_output=True, text=True, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_the_current_rule_never_switches_back_down(self):
        out = self.run_replay([call(1, 'claude-opus-5-5', 0, 20000), call(2, 'claude-haiku-5-5', 0, 21000)])
        self.assertIn('2 main-thread calls', out)
        self.assertRegex(out, r'go back down at every request, replayed: .* 1 model switches')
        self.assertRegex(out, r'current rule, replayed: .* 0 model switches')

    def test_no_transcript(self):
        self.assertIn('no main-thread call', self.run_replay([]))


if __name__ == '__main__':
    unittest.main()
