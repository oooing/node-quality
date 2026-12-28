"""Never use the real login key in this suite."""
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
import startup
from catalog import PanelError


class StartupTests(unittest.TestCase):
    def setUp(self):
        self.exe = Path(r'C:\Program Files\云鉴\node-quality.exe')
        self.enterContext(patch.object(startup, 'desktop_executable', return_value=self.exe))
        self.values = {'other': 'keep'}
        registry = MagicMock(REG_SZ=1)
        self.enterContext(patch.object(startup, 'winreg', registry, create=True))

        def query(key, name):
            if name not in self.values:
                raise FileNotFoundError
            return self.values[name], registry.REG_SZ

        registry.QueryValueEx.side_effect = query
        registry.SetValueEx.side_effect = lambda key, name, reserved, kind, text: self.values.update({name: text})
        registry.DeleteValue.side_effect = lambda key, name: self.values.pop(name)

    def test_login_modes(self):
        self.assertEqual(startup.preference(), 'off')
        for mode, suffix in [('tray', ' --tray'), ('window', '')]:
            self.assertEqual(startup.preference(mode), mode)
            self.assertEqual(self.values['云鉴'], f'"{self.exe}" --autostart{suffix}')
            self.assertEqual(startup.preference(), mode)
        self.assertEqual(startup.preference('off'), 'off')
        self.assertEqual(self.values, {'other': 'keep'})

    def test_unknown_commands_are_never_written_or_removed(self):
        with self.assertRaises(PanelError):
            startup.preference('other.exe')
        self.values['云鉴'] = 'other.exe'
        for mode in ('tray', 'off'):
            with self.assertRaises(PanelError):
                startup.preference(mode)
        self.assertEqual(self.values['云鉴'], 'other.exe')
