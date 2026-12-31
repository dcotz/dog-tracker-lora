"""Synthetic controls only. Never invoke ADB or an installed app."""
import unittest
from unittest.mock import patch
from contextvars import copy_context
import navigation as nav
import preflight as h


def tree(x=10):
    buttons = ''.join(f'<node package="{h.ANDROID}" class="android.widget.Button" '
                      f'text="icon&#10;{name}" enabled="true" clickable="true" '
                      f'bounds="[{x+i*20},100][{x+i*20+20},120]"/>'
                      for i, name in enumerate(nav.TABS))
    return f'<hierarchy><node package="{h.ANDROID}">{buttons}</node></hierarchy>'


class Navigation(unittest.TestCase):
    def test_selects_only_named_tabs(self):
        self.assertEqual(nav.button(tree(), "Tracking"), (60, 110))
        self.assertEqual(nav.button(tree(), "Status"), (80, 110))
        for name in ("Map", "Messages", "Disconnect"):
            with self.assertRaises(h.Missing):
                nav.button(tree(), name)

    def test_untrusted_or_ambiguous(self):
        duplicate = tree().replace('</hierarchy>', tree()[len('<hierarchy>'):])
        for raw in (tree().replace(h.ANDROID, 'foreign', 1), tree()[:-8], duplicate,
                    tree().replace('Status', 'Retry'), tree().replace('true', 'false')):
            with self.assertRaises(h.Missing):
                nav.button(raw, 'Status')

    def test_no_tap_on_movement_or_lost_focus(self):
        for second, focus in ((tree(15), [None, None]), (tree(), [None, None, h.Missing('focus')])):
            with patch.object(h, 'foreground', side_effect=focus), patch.object(h, 'screen', side_effect=[tree(), second]), patch.object(h, 'run') as command:
                with self.assertRaises(h.Missing):
                    nav.select({'tablet_serial':'demo'}, 'Tracking')
                command.assert_not_called()

    def test_single_tap(self):
        with patch.object(h, 'foreground'), patch.object(h, 'screen', return_value=tree()), patch.object(h, 'run') as command:
            nav.select({'tablet_serial':'demo'}, 'Status')
            command.assert_called_once_with('adb','-s','demo','shell','input','tap','80','110')

    def test_sdk_fallback(self):
        from pathlib import Path
        with patch("shutil.which", return_value=None), patch.object(Path, "is_file", return_value=True), patch.object(h.subprocess, "run") as run:
            run.return_value.stdout = b""
            h.run("adb", "devices")
            self.assertEqual(run.call_args.args[0], (str(Path.home() / "Library/Android/sdk/platform-tools/adb"), "devices"))

    def test_worker_scope(self):
        self.assertFalse(nav.automatic.get())
        token = nav.automatic.set(True)
        try:
            self.assertTrue(copy_context().run(nav.automatic.get))
        finally:
            nav.automatic.reset(token)
        self.assertFalse(nav.automatic.get())
