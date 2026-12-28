"""Manage only the current user's own Windows login entry for the packaged desktop."""
from pathlib import Path
import sys

from catalog import PanelError

if sys.platform == 'win32':
    import winreg

RUN_KEY = r'Software\Microsoft\Windows\CurrentVersion\Run'
ENTRY = '云鉴'


def desktop_executable():
    if sys.platform != 'win32' or not getattr(sys, 'frozen', False):
        raise PanelError('请在 Windows 安装版云鉴中设置开机启动。')
    desktop = Path(sys.executable).parent.parent / 'node-quality.exe'
    if not desktop.is_file():
        raise PanelError('未找到云鉴主程序，请检查安装目录。')
    return desktop


def read_mode(commands):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            value, kind = winreg.QueryValueEx(key, ENTRY)
    except FileNotFoundError:
        return 'off'
    for name, command in commands.items():
        if kind == winreg.REG_SZ and value.casefold() == command.casefold():
            return name
    raise PanelError('Windows 已有同名启动项，请先检查系统启动设置。')


def preference(mode=None):
    desktop = desktop_executable()
    commands = {'window': f'"{desktop}" --autostart',
                'tray': f'"{desktop}" --autostart --tray'}
    if mode is not None and mode not in ('off', 'window', 'tray'):
        raise PanelError('启动方式无效。')
    try:
        current = read_mode(commands)
        if mode is None or current == mode:
            return current
        if mode == 'off':
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, ENTRY)
        else:
            command = commands[mode]
            if len(command.encode('utf-16-le')) > 520:
                raise PanelError('安装路径过长，无法设置开机启动。')
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
                winreg.SetValueEx(key, ENTRY, 0, winreg.REG_SZ, command)
        if read_mode(commands) != mode:
            raise PanelError('Windows 未保存启动设置，请重新打开设置查看。')
        return mode
    except OSError as error:
        raise PanelError('无法访问 Windows 启动项，请检查系统权限。') from error
