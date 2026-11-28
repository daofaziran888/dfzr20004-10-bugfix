"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。"""
from __future__ import annotations

from app.routers import (
    resource,
    pipeline_routes,
    settlement_routes,
    verification_routes,
    discharge_routes,
)

# 固定路径的核验/结算/补称路由先注册，避免被通用的 /api/{module}/{id} 抢先匹配。
ROUTERS = [
    *verification_routes.ROUTERS,
    settlement_routes.router,
    discharge_routes.router,
    resource,
    pipeline_routes,
]
