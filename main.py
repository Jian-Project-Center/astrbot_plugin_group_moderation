# -*- coding: utf-8 -*-
"""AstrBot 群聊内容审核插件入口。"""

from __future__ import annotations

import shutil
from pathlib import Path

from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star

from .core.file_resolver import resolve_rules_file
from .core.paths import plugin_data_dir, sensitive_words_path
from .core.pipeline import ModerationPipeline
from .core.rules_import import SUPPORTED_SUFFIXES, import_rules_file, load_group_rules_text
from .core.words_admin import add_words, list_words, remove_words


class Main(Star):
    def __init__(self, context: Context, config: AstrBotConfig) -> None:
        super().__init__(context)
        self.config = config
        self.pipeline = ModerationPipeline(context, dict(config))

    async def initialize(self) -> None:
        data = plugin_data_dir()
        sw = sensitive_words_path()
        if not sw.exists():
            tmpl = Path(__file__).parent / "data_templates" / "sensitive_words.txt"
            if tmpl.exists():
                shutil.copyfile(tmpl, sw)
            else:
                sw.write_text("# 一行一个敏感词\n", encoding="utf-8")
        self.pipeline.update_config(dict(self.config))
        self.pipeline.reload()
        logger.info(
            f"[群聊审核] 已加载，数据目录: {data}，模式: {self.config.get('mode')}"
        )

    async def terminate(self) -> None:
        logger.info("[群聊审核] 已卸载")

    def _sync_config(self) -> None:
        self.pipeline.sync_config(dict(self.config))

    # ------------------------------------------------------------------
    # 消息监听：逐条群聊文本
    # ------------------------------------------------------------------

    @filter.platform_adapter_type(filter.PlatformAdapterType.AIOCQHTTP)
    @filter.event_message_type(filter.EventMessageType.GROUP_MESSAGE)
    async def on_group_message(self, event: AstrMessageEvent):
        try:
            self._sync_config()
            await self.pipeline.handle(event)
        except Exception as e:
            logger.error(f"[群聊审核] 处理消息异常: {e}")

    # ------------------------------------------------------------------
    # 管理指令
    # ------------------------------------------------------------------

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("mod_help")
    async def mod_help(self, event: AstrMessageEvent):
        """群聊审核帮助"""
        yield event.plain_result(
            "【群聊内容审核指令】\n"
            "/mod_status — 查看状态\n"
            "/mod_reload — 重载词库与群规\n"
            "/mod_import — 附带/链接群规文件导入（txt/md/docx/pdf）\n"
            "/mod_word_add 词1 词2 — 添加敏感词（当前群优先）\n"
            "/mod_word_del 词1 词2 — 删除敏感词\n"
            "/mod_word_list — 列出敏感词（最多 50 条）\n"
            "/mod_help — 本帮助"
        )

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("mod_status")
    async def mod_status(self, event: AstrMessageEvent):
        """查看群聊审核状态"""
        self._sync_config()
        gid = str(event.message_obj.group_id or "")
        rules = load_group_rules_text(gid) if gid else ""
        words = list_words(gid if gid else None)
        allowed = self.pipeline.group_allowed(gid) if gid else False
        actions = self.config.get("actions", {}) or {}
        esc = actions.get("escalation", {}) or {}
        yield event.plain_result(
            "【群聊内容审核】\n"
            f"启用: {bool(self.config.get('enabled', True))}\n"
            f"模式: {self.config.get('mode', 'local')}\n"
            f"当前群: {gid or '(非群聊)'}\n"
            f"本群在审: {allowed}\n"
            f"群规字数: {len(rules)}\n"
            f"敏感词条数: {len(words)}\n"
            f"模型后端: {(self.config.get('model') or {}).get('backend', 'astrbot')}\n"
            f"违规升级: {bool(esc.get('enabled', True))} "
            f"(禁言≥{esc.get('mute_threshold', 3)} / 踢出≥{esc.get('kick_threshold', 5)})"
        )

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("mod_reload")
    async def mod_reload(self, event: AstrMessageEvent):
        """重载敏感词与群规缓存"""
        self._sync_config()
        self.pipeline.reload()
        yield event.plain_result("已重载本地词库与群规缓存。")

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("mod_import")
    async def mod_import(self, event: AstrMessageEvent):
        """导入群规：附带文件或发送可下载链接"""
        gid = str(event.message_obj.group_id or "")
        if not gid:
            yield event.plain_result("请在群内使用该指令。")
            return

        file_path = await resolve_rules_file(event)
        if file_path is None:
            yield event.plain_result(
                "未找到群规文件。请：\n"
                "1) 发送 /mod_import 并附带文件；或\n"
                "2) /mod_import 后跟可直链下载的 http(s) 地址\n"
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
    @filter.command("mod_word_add")
    async def mod_word_add(self, event: AstrMessageEvent):
        """添加敏感词：/mod_word_add 词1 词2"""
        gid = str(event.message_obj.group_id or "") or None
        parts = (event.message_str or "").strip().split()
        # 去掉指令本身
        if parts and parts[0].lstrip("/！!").lower().startswith("mod_word_add"):
            parts = parts[1:]
        if not parts:
            yield event.plain_result("用法: /mod_word_add 词1 词2 …")
            return
        added, path = add_words(parts, group_id=gid)
        self.pipeline.reload()
        yield event.plain_result(f"已添加 {added} 个敏感词 -> {path}")

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("mod_word_del")
    async def mod_word_del(self, event: AstrMessageEvent):
        """删除敏感词：/mod_word_del 词1 词2"""
        gid = str(event.message_obj.group_id or "") or None
        parts = (event.message_str or "").strip().split()
        if parts and parts[0].lstrip("/！!").lower().startswith("mod_word_del"):
            parts = parts[1:]
        if not parts:
            yield event.plain_result("用法: /mod_word_del 词1 词2 …")
            return
        removed, path = remove_words(parts, group_id=gid)
        self.pipeline.reload()
        yield event.plain_result(f"已删除 {removed} 个敏感词 -> {path}")

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("mod_word_list")
    async def mod_word_list(self, event: AstrMessageEvent):
        """列出敏感词（最多 50）"""
        gid = str(event.message_obj.group_id or "") or None
        words = list_words(gid)
        if not words:
            yield event.plain_result("当前无敏感词。可用 /mod_word_add 添加。")
            return
        show = words[:50]
        more = len(words) - len(show)
        text = "、".join(show)
        if more > 0:
            text += f" …（还有 {more} 条）"
        yield event.plain_result(f"敏感词共 {len(words)} 条：\n{text}")
