"""Check click-only expansion, leave-to-close and playback actions without media."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest

spec = importlib.util.spec_from_file_location('music_island', Path(__file__).resolve().parents[1] / 'music-island.py')
music = importlib.util.module_from_spec(spec)
spec.loader.exec_module(music)


class InteractionTest(unittest.TestCase):
    def setUp(self):
        self.island = music.Island.__new__(music.Island)
        self.island.player = SimpleNamespace(props=SimpleNamespace(can_seek=True))
        self.island.close_timer = None
        self.island.hovered = self.island.pinned = False
        self.island.progress = 0
        self.targets = []
        self.island.animate = self.targets.append
        self.island.metadata = {'mpris:length': 100_000_000}
        self.island.canvas = SimpleNamespace(queue_draw=lambda: None)

    def test_hover_does_not_expand_and_click_does(self):
        self.island.enter()
        self.assertEqual(self.targets, [])
        self.island.click(None, SimpleNamespace(button=1, x=12, y=10))
        self.assertEqual(self.targets, [1])

    def test_leave_closes_even_after_click_and_reenter_cancels(self):
        self.island.pinned = True
        self.island.progress = 1
        self.island.leave(None, SimpleNamespace(detail=music.Gdk.NotifyType.NONLINEAR))
        loop = music.GLib.MainLoop()
        music.GLib.timeout_add(280, lambda: (loop.quit(), False)[1])
        loop.run()
        self.assertEqual(self.targets, [0])
        self.assertFalse(self.island.pinned)
        self.targets.clear()
        self.island.leave(None, SimpleNamespace(detail=music.Gdk.NotifyType.NONLINEAR))
        self.island.enter()
        music.GLib.timeout_add(280, lambda: (loop.quit(), False)[1])
        loop.run()
        self.assertEqual(self.targets, [])

    def test_controls_still_play_and_seek(self):
        actions = []
        self.island.progress = 1
        self.island.player.play_pause = lambda: actions.append('play')
        self.island.player.seek = lambda offset: actions.append(offset)
        self.island.player.set_position = lambda position: actions.append(position)
        for x in (192, 112, 272):
            self.island.click(None, SimpleNamespace(button=1, x=x, y=music.CONTROL_Y))
        self.island.click(None, SimpleNamespace(button=1, x=music.SEEK_X + music.SEEK_WIDTH / 2, y=music.SEEK_Y))
        self.assertEqual(actions, ['play', -10_000_000, 10_000_000, 50_000_000])


if __name__ == '__main__':
    unittest.main()
