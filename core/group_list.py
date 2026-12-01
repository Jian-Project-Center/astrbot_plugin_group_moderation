# -*- coding: utf-8 -*-
"""启用群名单读写（写回 AstrBotConfig）。"""

from __future__ import annotations

from typing import Any


def _control_list(config: dict[str, Any]) -> list[str]:
    divide = config.get("divide_group") or {}
    raw = divide.get("control_list") or []
    return [str(i).strip() for i in raw if str(i).strip()]


def set_group_enabled(config: Any, group_id: str, enabled: bool) -> str:
    """按当前黑/白名单模式，启用或停用某群。返回说明文案。"""
    divide = config.get("divide_group")
    if divide is None:
        config["divide_group"] = {}
        divide = config["divide_group"]
    method = str(divide.get("block_method", "whitelist") or "whitelist")
    lst = [str(i).strip() for i in (divide.get("control_list") or []) if str(i).strip()]
    gid = str(group_id).strip()

    if method == "whitelist":
        if enabled:
            if gid not in lst:
                lst.append(gid)
            msg = f"已将群 {gid} 加入白名单（开始审核）"
        else:
            lst = [x for x in lst if x != gid]
            msg = f"已将群 {gid} 移出白名单（停止审核）"
    else:
        # blacklist：名单内不审
        if enabled:
            lst = [x for x in lst if x != gid]
            msg = f"已将群 {gid} 移出黑名单（开始审核）"
        else:
            if gid not in lst:
                lst.append(gid)
            msg = f"已将群 {gid} 加入黑名单（停止审核）"

    divide["control_list"] = lst
    if hasattr(config, "save_config"):
        config.save_config()
    return msg
