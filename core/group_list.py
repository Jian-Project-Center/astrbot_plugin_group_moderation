# -*- coding: utf-8 -*-
"""启用群名单读写（写回 AstrBotConfig）。"""

from __future__ import annotations

from typing import Any

from .session_ids import extract_group_id, list_matches_group


def set_group_enabled(
    config: Any,
    group_id: str,
    enabled: bool,
    *,
    umo: str = "",
) -> str:
    """按当前黑/白名单模式，启用或停用某群。

    会写入群号；若提供 umo，同时写入完整 SID，方便跨平台精确匹配。
    """
    divide = config.get("divide_group")
    if divide is None:
        config["divide_group"] = {}
        divide = config["divide_group"]
    method = str(divide.get("block_method", "whitelist") or "whitelist")
    lst = [str(i).strip() for i in (divide.get("control_list") or []) if str(i).strip()]
    gid = str(group_id).strip()
    umo = str(umo or "").strip()

    def _remove_related(items: list[str]) -> list[str]:
        out: list[str] = []
        for x in items:
            if gid and (x == gid or extract_group_id(x) == gid):
                continue
            if umo and x == umo:
                continue
            out.append(x)
        return out

    if method == "whitelist":
        if enabled:
            lst = _remove_related(lst)
            if gid:
                lst.append(gid)
            if umo and umo not in lst:
                lst.append(umo)
            msg = f"已启用审核：群 {gid}" + (f"\nSID: {umo}" if umo else "")
        else:
            lst = _remove_related(lst)
            msg = f"已停用审核：群 {gid}"
    else:
        # blacklist：名单内不审
        if enabled:
            lst = _remove_related(lst)
            msg = f"已移出黑名单（开始审核）：群 {gid}"
        else:
            lst = _remove_related(lst)
            if gid:
                lst.append(gid)
            if umo and umo not in lst:
                lst.append(umo)
            msg = f"已加入黑名单（停止审核）：群 {gid}" + (
                f"\nSID: {umo}" if umo else ""
            )

    divide["control_list"] = lst
    if hasattr(config, "save_config"):
        config.save_config()
    return msg


def is_group_listed(config: dict[str, Any], group_id: str, umo: str = "") -> bool:
    divide = config.get("divide_group") or {}
    control = [
        str(i).strip() for i in (divide.get("control_list") or []) if str(i).strip()
    ]
    return list_matches_group(control, group_id=group_id, umo=umo)
