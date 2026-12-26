"""全量实战冒烟：经 start_all 网关点一遍工作台；无凭据跳过；锁班默认要跑。

模块划分：
- cases/portal.py  飞行门户只读
- cases/caac.py    菊芳／局方只读
- cases/oa.py      OA 只读
- cases/soc.py     SOC 只读
- cases/lock.py    门户锁班写（默认跑；主人明确说不跑才跳过）
- runner.py        起停统一入口与分派
"""

from __future__ import annotations

from .runner import SmokeConfig, run_full_smoke

__all__ = ["SmokeConfig", "run_full_smoke"]
