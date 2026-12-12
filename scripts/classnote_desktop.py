"""Local desktop entry: live source code with the installed app's user settings."""
import os
from pathlib import Path


def main():
    home=Path.home()
    os.environ.setdefault('CLASSNOTE_STATE_DIR',str(Path(os.environ.get('APPDATA',home))/'ClassNote'))
    os.environ.setdefault('CLASSNOTE_WORK_DIR',str(Path(os.environ.get('LOCALAPPDATA',home))/'ClassNote'))
    from gui import main as start_gui
    start_gui()


if __name__=='__main__':main()
