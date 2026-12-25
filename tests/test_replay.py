import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPLAY = Path(__file__).resolve().parent.parent / 'variants/default/replay/replay.py'


def call(number, model, read, write):
    usage = {'input_tokens': 10, 'output_tokens': 100, 'cache_read_input_tokens': read,
'cache_creation_input_tokens': write}
    return {'type': 'assistant', 'timestamp': f'2026-01-01T10:0{number}:00Z', 'effort': 'medium',
            'message': {'id': f'msg_{number}', 'model': model, 'usage': usage}}


class ReplayTest(unittest.TestCase):
    def run_replay(self, rows):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, 's.jsonl').write_text('\n'.join(json.dumps(r) for r in rows), encoding='utf-8')
            env = {**os.environ, 'PROMPT_ROUTER_TRANSCRIPTS': str(Path(tmp, '*.jsonl'))}
            env.pop('PROMPT_ROUTER_PRICES', None)
            result = subprocess.run([sys.executable, str(REPLAY), '--since', '2026-01-01T00:00'],
                                    capture_output=True, text=True, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_the_current_rule_never_switches_back_down(self):
        out = self.run_replay([call(1, 'claude-opus-5-5', 0, 20000), call(2, 'claude-haiku-5-5', 0, 21000)])
        self.assertIn('2 main-thread calls', out)
        self.assertRegex(out, r'go back down at every request, replayed: .* 1 model switches')
        self.assertRegex(out, r'current rule, replayed: .* 0 model switches')

    def test_replay_json_beside_the_script_sets_the_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp, 'replay.py')
            script.write_text(REPLAY.read_text(encoding='utf-8'), encoding='utf-8')  # noqa: E501
            Path(tmp, 'prices.json').write_text(REPLAY.with_name('prices.json').read_text(encoding='utf-8'), encoding='utf-8')  # noqa: E501
            Path(tmp, 's.jsonl').write_text(json.dumps(call(1, 'claude-opus-5-5', 0, 20000)), encoding='utf-8')  # noqa: E501
            Path(tmp, 'replay.json').write_text(json.dumps({'transcripts': [str(Path(tmp, '*.jsonl'))]}), encoding='utf-8')  # noqa: E501
            env = {k: v for k, v in os.environ.items() if not k.startswith('PROMPT_ROUTER_')}
            result = subprocess.run([sys.executable, str(script), '--since', '2026-01-01T00:00'],
                                    capture_output=True, text=True, env=env)
        self.assertIn('1 main-thread calls', result.stdout, result.stderr)

    def test_no_transcript(self):
        self.assertIn('no main-thread call', self.run_replay([]))


if __name__ == '__main__':
    unittest.main()
