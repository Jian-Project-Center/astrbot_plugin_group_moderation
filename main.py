# -*- coding: utf-8 -*-
"""AstrBot 群聊内容审核插件入口。"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star

from .core.file_resolver import resolve_rules_file
from .core.group_list import set_group_enabled
from .core.paths import plugin_data_dir, sensitive_words_path
from .core.pipeline import ModerationPipeline
from .core.rules_import import (
    SUPPORTED_SUFFIXES,
    import_rules_file,
    load_group_rules_text,
    save_rules_text,
)
from .core.session_ids import extract_group_id, session_info
from .core.web_api import WebApiRegistrar
from .core.word_presets import default_preset_ids, list_presets, words_for_presets
from .core.words_admin import add_words, list_words, remove_words

_MODE_MAP = {
    "本地": "local",
    "模型": "model",
    "混合": "hybrid",
    "local": "local",
    "model": "model",
    "hybrid": "hybrid",
}

_PRESET_ALIAS = {
    "广告": "ads", "广告引流": "ads",
    "博彩": "gambling", "赌博": "gambling",
    "诈骗": "scam",
    "违禁": "illegal", "违禁交易": "illegal",
    "低俗": "adult", "色情": "adult",
    "辱骂": "abuse",
    "盼震": "quake", "伪预测": "quake", "地震谣言": "quake", "quake": "quake",
    "暴恐": "violence", "涉枪": "violence", "violence": "violence",
    "英文": "en", "en": "en",
    "列表": "list", "帮助": "list", "list": "list",
    "ads": "ads", "gambling": "gambling", "scam": "scam",
    "illegal": "illegal", "adult": "adult", "abuse": "abuse",
}


def _strip_cmd(message_str: str, *cmds: str) -> str:
    text = (message_str or "").strip()
    text = re.sub(r"^[／/！!]*", "", text)
    for cmd in cmds:
        pattern = re.compile(rf"^{re.escape(cmd)}\s*", re.IGNORECASE)
        new = pattern.sub("", text, count=1)
        if new != text:
            return new.strip()
    return text.strip()


class Main(Star):
    def __init__(self, context: Context, config: AstrBotConfig) -> None:
        super().__init__(context)
        self.config = config
        self.pipeline = ModerationPipeline(context, dict(config))
        self._web_api = WebApiRegistrar(context, config, self.pipeline)

    async def initialize(self) -> None:
        data = plugin_data_dir()
        sw = sensitive_words_path()
        tmpl = Path(__file__).parent / "data_templates" / "sensitive_words.txt"
        need_seed = not sw.exists()
        if sw.exists():
            body = [
                ln.strip()
                for ln in sw.read_text(encoding="utf-8", errors="replace").splitlines()
                if ln.strip() and not ln.strip().startswith("#")
            ]
            need_seed = len(body) == 0
        if need_seed and tmpl.exists():
            shutil.copyfile(tmpl, sw)
        elif not sw.exists():
            sw.write_text("# 一行一个敏感词\n", encoding="utf-8")
        self.pipeline.update_config(dict(self.config))
        self.pipeline.reload()
        logger.info(
            f"[群聊审核] 已加载，数据目录: {data}，模式: {self.config.get('mode')}"
        )
        # 可选自检：存在 _ai_selftest.flag 则延迟等待 Provider 就绪后跑一次模型判定
        flag = data / "_ai_selftest.flag"
        if flag.exists():
            try:
                flag.unlink(missing_ok=True)
            except Exception:
                pass
            import asyncio

            async def _selftest() -> None:
                await asyncio.sleep(12)
                sample = "无界群人太少了，我要拉人进群"
                try:
                    r = await self.pipeline.model.judge(
                        "0",
                        sample,
                        default_action="delete",
                        local_hint="命中：拉人进群（启动自检）",
                    )
                    out = data / "_ai_selftest_result.txt"
                    out.write_text(
                        f"violate={r.violate}\naction={r.action}\n"
                        f"reason={r.reason}\nsource={r.source}\n",
                        encoding="utf-8",
                    )
                    logger.info(
                        f"[群聊审核] AI自检完成 violate={r.violate} reason={r.reason}"
                    )
                except Exception as e:
                    logger.error(f"[群聊审核] AI自检异常: {e}")
                    try:
                        (data / "_ai_selftest_result.txt").write_text(
                            f"error={e}\n", encoding="utf-8"
                        )
                    except Exception:
                        pass

            try:
                asyncio.create_task(_selftest())
            except Exception as e:
                logger.warning(f"[群聊审核] 无法调度 AI自检: {e}")

    async def terminate(self) -> None:
        logger.info("[群聊审核] 已卸载")

    def _sync_config(self) -> None:
        self.pipeline.sync_config(dict(self.config))

    def _require_group(self, event: AstrMessageEvent) -> str | None:
        gid = str(event.message_obj.group_id or "")
        return gid or None

    @filter.platform_adapter_type(filter.PlatformAdapterType.AIOCQHTTP)
    @filter.event_message_type(filter.EventMessageType.GROUP_MESSAGE)
    async def on_group_message(self, event: AstrMessageEvent):
        try:
            self._sync_config()
            await self.pipeline.handle(event)
        except Exception as e:
            logger.error(f"[群聊审核] 处理消息异常: {e}")

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("审核会话", alias={"审核SID", "审核sid"})
    async def cmd_session(self, event: AstrMessageEvent):
        """查看当前群聊 SID/UMO"""
        info = session_info(event)
        umo = info.get("umo") or ""
        gid = info.get("group_id") or ""
        tip = (
            "把下面 UMO 填进插件配置「分群控制 → 群号/会话 SID 列表」"
            "或「管理通知 → 通知会话 SID」。\n"
            "也可只填群号；名单同时支持群号与完整 UMO。\n"
            "本群快速启停可用 /审核开启 与 /审核关闭（会自动写入群号+UMO）。"
        )
        yield event.plain_result(
            "【本群会话标识】\n"
            f"UMO/SID:\n{umo or '(无)'}\n"
            f"群号 group_id: {gid or '(无)'}\n"
            f"session_id: {info.get('session_id') or '(无)'}\n"
            f"平台: {info.get('platform') or '(无)'} "
            f"({info.get('platform_id') or '-'})\n"
            f"消息类型: {info.get('message_type') or '(无)'}\n"
            f"Bot self_id: {info.get('self_id') or '(无)'}\n"
            f"发送者: {info.get('sender_name')} ({info.get('sender_id')})\n"
            f"解析群号: {extract_group_id(umo) if umo else gid or '(无)'}\n"
            f"\n{tip}"
        )

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("审核帮助", alias={"群聊审核", "审核指令"})
    async def cmd_help(self, event: AstrMessageEvent):
        """群聊审核帮助"""
        yield event.plain_result(
            "【群聊内容审核指令】\n"
            "/审核会话 — 查看本群 SID/UMO（配置名单与通知用）\n"
            "/审核状态 — 状态\n"
            "/审核模式 本地|模型|混合 — 切换判定模式\n"
            "/审核开启 | /审核关闭 — 本群加入/移出审核名单（写群号+UMO）\n"
            "/审核重载 — 重载缓存\n"
            "/审核导入群规 — 附件/直链/引用文件导入群规\n"
            "/审核群规 — 预览本群群规\n"
            "/审核写群规 正文… — 直接写入群规文本\n"
            "/审核加词 /审核删词 /审核词表 — 敏感词\n"
            "/审核词库 [广告|博彩|诈骗|违禁|低俗|辱骂|盼震|暴恐|英文] — 导入常用违禁词（默认全套）\n"
            "/审核清违规 [@人|QQ] — 清违规计数\n"
            "/审核测AI [可选样例句] — 测试模型判定\n"
            "/审核帮助 — 本帮助\n"
            "WebUI：插件详情 → dashboard / rules / words"
        )

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("审核测AI", alias={"审核测模型"})
    async def cmd_test_ai(self, event: AstrMessageEvent):
        """测试模型判定是否可用"""
        self._sync_config()
        gid = self._require_group(event) or "0"
        umo = str(getattr(event, "unified_msg_origin", "") or "")
        sample = _strip_cmd(event.message_str, "审核测AI", "审核测模型")
        if not sample:
            sample = "无界群人太少了，我要拉人进群"
        model_cfg = self.config.get("model") or {}
        try:
            result = await self.pipeline.model.judge(
                gid,
                sample,
                umo=umo or None,
                default_action="delete",
                local_hint="命中：拉人进群（自检）",
            )
            yield event.plain_result(
                "【模型判定自检】\n"
                f"backend: {model_cfg.get('backend', 'astrbot')}\n"
                f"provider_id: {model_cfg.get('provider_id') or '(会话默认)'}\n"
                f"样例: {sample}\n"
                f"violate: {result.violate}\n"
                f"action: {result.action}\n"
                f"reason: {result.reason}\n"
                f"source: {result.source}"
            )
        except Exception as e:
            logger.error(f"[群聊审核] 测AI失败: {e}")
            yield event.plain_result(f"模型自检失败: {e}")

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("审核状态")
    async def cmd_status(self, event: AstrMessageEvent):
        """查看群聊审核状态"""
        self._sync_config()
        gid = self._require_group(event) or ""
        rules = load_group_rules_text(gid) if gid else ""
        words = list_words(gid if gid else None)
        umo_now = str(getattr(event, "unified_msg_origin", "") or "")
        allowed = self.pipeline.group_allowed(gid, umo=umo_now) if gid else False
        actions = self.config.get("actions", {}) or {}
        esc = actions.get("escalation", {}) or {}
        divide = self.config.get("divide_group", {}) or {}
        notice = self.config.get("notice", {}) or {}
        info = session_info(event)
        mode = self.config.get("mode", "local")
        mode_zh = {"local": "本地", "model": "模型", "hybrid": "混合"}.get(mode, mode)
        yield event.plain_result(
            "【群聊内容审核】\n"
            f"启用: {bool(self.config.get('enabled', True))}\n"
            f"模式: {mode_zh} ({mode})\n"
            f"名单: {divide.get('block_method', 'whitelist')} "
            f"({len(divide.get('control_list') or [])} 个)\n"
            f"当前群: {gid or '(非群聊)'}\n"
            f"本群 SID/UMO:\n{info.get('umo') or '(无)'}\n"
            f"本群在审: {allowed}\n"
            f"群规字数: {len(rules)}\n"
            f"敏感词条数: {len(words)}\n"
            f"模型后端: {(self.config.get('model') or {}).get('backend', 'astrbot')}\n"
            f"Provider: {(self.config.get('model') or {}).get('provider_id') or '(会话默认)'}\n"
            f"命中复核: {bool((self.config.get('model') or {}).get('hybrid_confirm_hit', True))}\n"
            f"未命中调模型: {bool((self.config.get('model') or {}).get('hybrid_on_miss', False))}\n"
            f"违规通知: {bool(notice.get('enabled'))} "
            f"会话数={len(notice.get('notify_sessions') or [])}\n"
            f"违规升级: {bool(esc.get('enabled', True))} "
            f"(禁言≥{esc.get('mute_threshold', 3)} / 踢出≥{esc.get('kick_threshold', 5)})"
        )

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("审核模式")
    async def cmd_mode(self, event: AstrMessageEvent, mode: str = ""):
        """切换判定模式：本地 / 模型 / 混合"""
        raw = (mode or _strip_cmd(event.message_str, "审核模式")).strip()
        mapped = _MODE_MAP.get(raw.lower() if raw.isascii() else raw)
        if not mapped:
            cur = self.config.get("mode", "local")
            cur_zh = {"local": "本地", "model": "模型", "hybrid": "混合"}.get(cur, cur)
            yield event.plain_result(
                f"当前模式: {cur_zh}\n用法: /审核模式 本地|模型|混合"
            )
            return
        self.config["mode"] = mapped
        if hasattr(self.config, "save_config"):
            self.config.save_config()
        self._sync_config()
        zh = {"local": "本地", "model": "模型", "hybrid": "混合"}[mapped]
        yield event.plain_result(f"判定模式已切换为: {zh}")

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("审核开启", alias={"审核开"})
    async def cmd_group_on(self, event: AstrMessageEvent):
        """将本群加入审核启用名单"""
        gid = self._require_group(event)
        if not gid:
            yield event.plain_result("请在群内使用。")
            return
        umo = str(getattr(event, "unified_msg_origin", "") or "")
        msg = set_group_enabled(self.config, gid, True, umo=umo)
        self._sync_config()
        yield event.plain_result(msg)

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("审核关闭", alias={"审核关"})
    async def cmd_group_off(self, event: AstrMessageEvent):
        """将本群移出审核启用名单"""
        gid = self._require_group(event)
        if not gid:
            yield event.plain_result("请在群内使用。")
            return
        umo = str(getattr(event, "unified_msg_origin", "") or "")
        msg = set_group_enabled(self.config, gid, False, umo=umo)
        self._sync_config()
        yield event.plain_result(msg)

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("审核重载", alias={"审核刷新"})
    async def cmd_reload(self, event: AstrMessageEvent):
        """重载敏感词与群规缓存"""
        self._sync_config()
        self.pipeline.reload()
        yield event.plain_result("已重载本地词库与群规缓存。")

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("审核导入群规", alias={"审核导入"})
    async def cmd_import(self, event: AstrMessageEvent):
        """导入群规：附件、直链或引用文件消息"""
        gid = self._require_group(event)
        if not gid:
            yield event.plain_result("请在群内使用该指令。")
            return
        file_path = await resolve_rules_file(event)
        if file_path is None:
            yield event.plain_result(
                "未找到群规文件。请：\n"
                "1) /审核导入群规 并附带文件；或\n"
                "2) /审核导入群规 https://.../rules.md；或\n"
                "3) 引用一条文件消息后发送 /审核导入群规；或\n"
                "4) /审核写群规 直接粘贴群规正文\n"
                f"支持: {', '.join(sorted(SUPPORTED_SUFFIXES))}"
            )
            return
        try:
            out = import_rules_file(gid, file_path)
            self.pipeline.local.invalidate_group(gid)
            self.pipeline.reload()
            preview = load_group_rules_text(gid)[:120].replace("\n", " ")
            yield event.plain_result(
                f"群规已导入：{out.name}（{out.stat().st_size} 字节）\n预览: {preview}…"
            )
        except Exception as e:
            logger.error(f"[群聊审核] 导入群规失败: {e}")
            yield event.plain_result(f"导入失败: {e}")

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("审核群规")
    async def cmd_rules(self, event: AstrMessageEvent):
        """预览本群群规"""
        gid = self._require_group(event)
        if not gid:
            yield event.plain_result("请在群内使用。")
            return
        text = load_group_rules_text(gid)
        if not text:
            yield event.plain_result(
                "本群尚未导入群规。可用 /审核导入群规 或 /审核写群规。"
            )
            return
        show = text if len(text) <= 1500 else text[:1500] + "\n…（已截断）"
        yield event.plain_result(f"【本群群规】共 {len(text)} 字\n{show}")

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("审核写群规")
    async def cmd_rules_set(self, event: AstrMessageEvent):
        """直接写入群规文本"""
        gid = self._require_group(event)
        if not gid:
            yield event.plain_result("请在群内使用。")
            return
        body = _strip_cmd(event.message_str, "审核写群规")
        if not body:
            yield event.plain_result("用法: /审核写群规 这里粘贴群规全文")
            return
        try:
            out = save_rules_text(gid, body)
            self.pipeline.local.invalidate_group(gid)
            self.pipeline.reload()
            yield event.plain_result(f"群规已写入（{out.stat().st_size} 字节）。")
        except Exception as e:
            yield event.plain_result(f"写入失败: {e}")

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("审核加词")
    async def cmd_word_add(self, event: AstrMessageEvent):
        """添加敏感词"""
        gid = self._require_group(event)
        body = _strip_cmd(event.message_str, "审核加词")
        parts = body.split() if body else []
        if not parts:
            yield event.plain_result("用法: /审核加词 词1 词2 …")
            return
        added, path = add_words(parts, group_id=gid)
        self.pipeline.reload()
        yield event.plain_result(f"已添加 {added} 个敏感词 -> {path}")

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("审核删词")
    async def cmd_word_del(self, event: AstrMessageEvent):
        """删除敏感词"""
        gid = self._require_group(event)
        body = _strip_cmd(event.message_str, "审核删词")
        parts = body.split() if body else []
        if not parts:
            yield event.plain_result("用法: /审核删词 词1 词2 …")
            return
        removed, path = remove_words(parts, group_id=gid)
        self.pipeline.reload()
        yield event.plain_result(f"已删除 {removed} 个敏感词 -> {path}")

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("审核词表")
    async def cmd_word_list(self, event: AstrMessageEvent):
        """列出敏感词（最多 50）"""
        gid = self._require_group(event)
        words = list_words(gid)
        if not words:
            yield event.plain_result("当前无敏感词。可用 /审核加词 添加。")
            return
        show = words[:50]
        more = len(words) - len(show)
        text = "、".join(show)
        if more > 0:
            text += f" …（还有 {more} 条）"
        yield event.plain_result(f"敏感词共 {len(words)} 条：\n{text}")

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("审核词库", alias={"审核预设词"})
    async def cmd_word_preset(self, event: AstrMessageEvent):
        """导入内置违禁词预设"""
        gid = self._require_group(event)
        body = _strip_cmd(event.message_str, "审核词库", "审核预设词")
        raw_parts = [p for p in body.split() if p.strip()] if body else []
        items = list_presets()
        known = {it["id"] for it in items}
        parts: list[str] = []
        for p in raw_parts:
            mapped = _PRESET_ALIAS.get(p) or _PRESET_ALIAS.get(p.lower())
            parts.append(mapped or p)
        if parts == ["list"]:
            lines = [
                f"{it['title']}（{it['id']}，{it['count']}条）"
                + (" · 默认" if it.get("default") else "")
                for it in items
            ]
            yield event.plain_result("可用预设：\n" + "\n".join(lines))
            return
        if not parts:
            parts = default_preset_ids()
        bad = [p for p in parts if p not in known]
        if bad:
            yield event.plain_result(
                f"未知预设: {', '.join(bad)}。可用 /审核词库 列表 查看。"
            )
            return
        words = words_for_presets(parts)
        added, path = add_words(words, group_id=gid)
        self.pipeline.reload()
        title_map = {it["id"]: it["title"] for it in items}
        names = "、".join(title_map.get(p, p) for p in parts)
        yield event.plain_result(
            f"已导入预设 {names}：新增 {added} / 合计 {len(words)} -> {path}"
        )

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("审核清违规")
    async def cmd_clear_violations(self, event: AstrMessageEvent, user: str = ""):
        """清除违规计数"""
        gid = self._require_group(event)
        if not gid:
            yield event.plain_result("请在群内使用。")
            return
        target = (user or "").strip()
        if not target:
            body = _strip_cmd(event.message_str, "审核清违规")
            import astrbot.api.message_components as Comp

            for seg in event.message_obj.message or []:
                if isinstance(seg, Comp.At) or seg.__class__.__name__ == "At":
                    qq = getattr(seg, "qq", None)
                    if qq and str(qq) not in {"all", "0"}:
                        target = str(qq)
                        break
            if not target:
                m = re.search(r"(\d{5,})", body)
                target = m.group(1) if m else str(event.get_sender_id())
        else:
            m = re.search(r"(\d{5,})", target)
            if m:
                target = m.group(1)

        self.pipeline.violations.clear_user(gid, target)
        yield event.plain_result(f"已清除群 {gid} 用户 {target} 的违规计数。")

