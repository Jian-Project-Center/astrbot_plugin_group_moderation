# -*- coding: utf-8 -*-
"""内置常用违禁词预设包。"""

from __future__ import annotations

from typing import Any

PRESETS: dict[str, dict[str, Any]] = {
    "ads": {
        "title": "广告引流",
        "desc": "兼职刷单、加微拉群、代购推销等常见广告话术",
        "default": True,
        "words": [
            "加微信",
            "加薇信",
            "加VX",
            "加vx",
            "加V信",
            "加扣扣",
            "私聊领取",
            "私聊详谈",
            "扫码进群",
            "扫码加群",
            "免费进群",
            "拉人进群",
            "日赚",
            "日结兼职",
            "线上兼职",
            "刷单赚钱",
            "刷单兼职",
            "代刷信誉",
            "点击领取",
            "限时免费领",
            "免费领取",
            "有意者私聊",
            "加我领取",
            "代理招商",
            "加盟代理",
            "微商代理",
            "淘宝客服",
            "代开发票",
            "刻章办证",
            "办假证",
            "假身份证",
            "高仿证件",
            "信用卡套现",
            "无抵押贷款",
            "小额贷款秒批",
            "回复可见",
            "详情请进入",
            "请点击进入",
            "帮忙点一下",
            "兼职日结",
            "招代理",
            "招兼职",
            "稳赚不赔",
            "包教会",
            "零投入高回报"
        ],
    },
    "gambling": {
        "title": "博彩赌博",
        "desc": "彩票赌场、投注返水等",
        "default": True,
        "words": [
            "网上赌场",
            "网络赌博",
            "六合彩",
            "时时彩",
            "百家乐",
            "赌球平台",
            "足球投注",
            "网上博彩",
            "博彩平台",
            "押注平台",
            "真人荷官",
            "开户送彩金",
            "投注返水",
            "稳赚彩票",
            "曾道人内幕",
            "地下钱庄",
            "彩票预测",
            "澳门赌场",
            "娱乐城开户",
            "威尼斯人开户"
        ],
    },
    "scam": {
        "title": "诈骗诱导",
        "desc": "杀猪盘、刷流水、中奖冻结等常见骗术话术",
        "default": True,
        "words": [
            "杀猪盘",
            "资金盘",
            "投资返利",
            "高额返佣",
            "刷流水",
            "代付刷单",
            "中奖通知",
            "恭喜中奖",
            "账户冻结",
            "安全账户",
            "验证码发给我",
            "把验证码告诉我",
            "公检法来电",
            "配合调查转账",
            "点击领取奖金",
            "空投领币",
            "链上空投",
            "稳赚项目",
            "内幕荐股",
            "荐股老师",
            "带单老师",
            "合约跟单必赚",
            "免费领取USDT",
            "点击链接领奖"
        ],
    },
    "illegal": {
        "title": "违禁交易",
        "desc": "枪支、毒品、假钞等违法交易相关词组",
        "default": True,
        "words": [
            "出售枪支",
            "买卖枪支",
            "枪支弹药",
            "仿真枪出售",
            "出售假钞",
            "假币批发",
            "冰毒出售",
            "出售大麻",
            "出售可卡因",
            "毒品批发",
            "迷药出售",
            "催情药出售",
            "窃听器材出售",
            "开锁器材出售",
            "高考答案出售",
            "替考包过",
            "隐形耳机考试",
            "买卖人体器官",
            "售肾"
        ],
    },
    "adult": {
        "title": "低俗色情",
        "desc": "常见色情引流词组（偏词组，减少误伤）",
        "default": True,
        "words": [
            "约炮",
            "裸聊",
            "色情资源",
            "黄色网站",
            "上门特殊服务",
            "一夜情服务",
            "援交信息",
            "色情直播",
            "成人直播约",
            "包夜服务",
            "楼凤上门",
            "色情片下载",
            "约个妞",
            "小姐上门"
        ],
    },
    "abuse": {
        "title": "辱骂人身攻击",
        "desc": "可选包；短词可能误伤，默认不写入主词库",
        "default": False,
        "words": [
            "草泥马",
            "操你妈",
            "操你全家",
            "你妈死了",
            "死全家",
            "脑残吧",
            "智障吧",
            "滚蛋傻逼",
            "傻叉",
            "狗日的",
            "去死吧",
            "人肉开盒",
            "开盒曝光"
        ],
    },
}


def list_presets() -> list[dict[str, Any]]:
    items = []
    for pid, pack in PRESETS.items():
        items.append(
            {
                "id": pid,
                "title": pack["title"],
                "desc": pack["desc"],
                "default": bool(pack.get("default")),
                "count": len(pack.get("words") or []),
            }
        )
    return items


def words_for_preset(preset_id: str) -> list[str]:
    pack = PRESETS.get(preset_id)
    if not pack:
        return []
    return [str(w).strip() for w in (pack.get("words") or []) if str(w).strip()]


def words_for_presets(preset_ids: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for pid in preset_ids:
        for w in words_for_preset(pid):
            if w not in seen:
                seen.add(w)
                out.append(w)
    return out
