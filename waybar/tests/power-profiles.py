"""Power selection regressions, without changing the running machine."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('power_profile', Path(__file__).resolve().parents[1] / 'power-profile.py')
power = importlib.util.module_from_spec(spec)
spec.loader.exec_module(power)


class PowerProfilesTest(unittest.TestCase):
    def run_action(self, flag, responses, commands=None):
        with patch.object(power.sys, 'argv', ['power-profile.py', flag]), \
             patch.object(power, 'power', side_effect=responses), \
             patch.object(power.subprocess, 'run', side_effect=commands) as run, \
             contextlib.redirect_stderr(io.StringIO()):
            result = power.main()
        return result, run.call_args_list

    def test_cycle_skips_unsupported_performance_and_refreshes(self):
        result, calls = self.run_action('--cycle', ['balanced', '* balanced:\n  power-saver:', 'power-saver'])
        self.assertEqual(result, 0)
        self.assertEqual(calls[0].args[0], ['powerprofilesctl', 'set', 'power-saver'])
        self.assertEqual(calls[1].args[0], ['pkill', '-RTMIN+9', '-x', 'waybar'])

    def test_menu_selects_exact_profile(self):
        result, calls = self.run_action('--menu', ['power-saver', 'performance:\nbalanced:\n* power-saver:', 'performance'],
            [subprocess.CompletedProcess([], 0, '2\n'), subprocess.CompletedProcess([], 0), subprocess.CompletedProcess([], 0)])
        self.assertEqual(result, 0)
        self.assertIn('Battery Saver  ✓', calls[0].kwargs['input'])
        self.assertEqual(calls[1].args[0], ['powerprofilesctl', 'set', 'performance'])

    def test_cancel_does_not_change_profile(self):
        result, calls = self.run_action('--menu', ['balanced', '* balanced:\npower-saver:'],
            [subprocess.CompletedProcess([], 1, '')])
        self.assertEqual(result, 0)
        self.assertEqual(len(calls), 1)

    def test_failed_set_reports_failure_without_refresh(self):
        result, calls = self.run_action('--cycle', ['balanced', '* balanced:\npower-saver:'],
            [subprocess.CalledProcessError(1, 'powerprofilesctl'), subprocess.CompletedProcess([], 0)])
        self.assertEqual(result, 1)
        self.assertEqual(calls[1].args[0][0], 'notify-send')

    def test_label_matches_real_active_profile(self):
        output = io.StringIO()
        with patch.object(power.sys, 'argv', ['power-profile.py']), \
             patch.object(power, 'power', return_value='power-saver'), \
             contextlib.redirect_stdout(output):
            self.assertEqual(power.main(), 0)
        label = json.loads(output.getvalue())
        self.assertEqual(label['class'], 'power-saver')
        self.assertIn('Battery Saver', label['text'])


if __name__ == '__main__':
    unittest.main()
