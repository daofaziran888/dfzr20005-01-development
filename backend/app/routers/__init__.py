"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。"""
from __future__ import annotations

from app.routers import resource, waitlist

# waitlist 含 /api/migration_waitlist/board 等固定路径，必须在动态资源路由之前注册。
ROUTERS = [waitlist, resource]
