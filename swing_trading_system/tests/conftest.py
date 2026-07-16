import sys
from pathlib import Path

# Make the project root importable (config.*, src.*) the same way
# main.py / auto_alert.py already do at the top of each script.
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
