import sys
from pathlib import Path

# Let tests import the project no matter where pytest is started from.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
