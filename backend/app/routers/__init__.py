"""业务路由汇总：专项语义路由在前，通用模块资源路由兜底。"""
from __future__ import annotations

from app.routers import rain_supply, resource

ROUTERS = [rain_supply, resource]
