"""蜂场选址领域服务：蜂场作为整个业务链条的起点，被蜂群、转场、花期、采收、溯源、有机认证等多模块引用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class ApiarySiteService(BaseModuleService):
    MODULE = "apiary_site"
    ENTITY = "蜂场"
    OPERATION_TERM = "登记蜂场"
    LIST_FIELDS = ["地理位置", "蜜源植被", "通风朝向", "水源距离", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["地理位置", "蜜源植被", "通风朝向"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"登记蜂场": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]