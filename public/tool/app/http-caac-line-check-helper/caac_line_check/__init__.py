"""菊芳机长年度只读导出工作台（技术包名 caac_line_check）。"""

import sys
from pathlib import Path


_shared_root = Path(__file__).resolve().parents[2] / "_shared"
if _shared_root.is_dir() and str(_shared_root) not in sys.path:
    sys.path.insert(0, str(_shared_root))
