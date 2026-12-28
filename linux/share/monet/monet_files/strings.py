"""Use the Files catalog without loading the drive and bookmark readers."""
import gettext
from pathlib import Path

tr = gettext.translation('monet', localedir=str(Path(__file__).resolve().parents[2] / 'locale'),
                         fallback=True).gettext
