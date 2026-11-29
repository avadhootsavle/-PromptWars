"""Route ShopSense API requests through the shared HTTP handler on Vercel."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from server import Handler


class handler(Handler):
    pass
