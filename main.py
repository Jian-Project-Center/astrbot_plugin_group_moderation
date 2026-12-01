# -*- coding: utf-8 -*-
"""AstrBot 群聊内容审核插件入口。"""

from __future__ import annotations

import shutil
from pathlib import Path

from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star

from .core.paths import plugin_data_dir, sensitive_words_path
from .core.pipeline import ModerationPipeline
from .core.rules_import import SUPPORTED_SUFFIXES, import_rules_file, load_group_rules_text


class Main(Star):
    def __init__(self, context: Context, config: AstrBotConfig) -> None:
        super().__init__(context)
        self.config = config
        self.pipeline = ModerationPipeline(context, dict(config))

    async def initialize(self) -> None:
        data = plugin_data_dir()
        sw = sensitive_words_path()
        if not sw.exists():
            # 从插件模板拷一份空词库
            tmpl = Path(__file__).parent / "data_templates" / "sensitive_words.txt"
            if tmpl.exists():
                shutil.copyfile(tmpl, sw)
            else:
                sw.write_text("# 一行一个敏感词\n", encoding="utf-8")
        self.pipeline.update_config(dict(self.config))
        logger.info(f"[群聊审核] 已加载，数据目录: {data}，模式: {self.config.get('mode')}")

    async def terminate(self) -> None:
        logger.info("[群聊审核] 已卸载")

    def _refresh_config(self) -> None:
        self.pipeline.update_config(dict(self.config))

    # ------------------------------------------------------------------
    # 消息监听：逐条群聊文本
    # ------------------------------------------------------------------

    @filter.platform_adapter_type(filter.PlatformAdapterType.AIOCQHTTP)
    @filter.event_message_type(filter.EventMessageType.GROUP_MESSAGE)
    async def on_group_message(self, event: AstrMessageEvent):
        try:
            self._refresh_config()
            await self.pipeline.handle(event)
        except Exception as e:
            logger.error(f"[群聊审核] 处理消息异常: {e}")

    # ------------------------------------------------------------------
    # 管理指令
    # ------------------------------------------------------------------

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("mod_status")
    async def mod_status(self, event: AstrMessageEvent):
        """查看群聊审核状态"""
        self._refresh_config()
        gid = str(event.message_obj.group_id or "")
        rules = load_group_rules_text(gid) if gid else ""
        sw = sensitive_words_path(gid if gid else None)
        words = 0
        if sw.exists():
            words = sum(
                1
                for line in sw.read_text(encoding="utf-8", errors="replace").splitlines()
                if line.strip() and not line.strip().startswith("#")
            )
        allowed = self.pipeline.group_allowed(gid) if gid else False
        yield event.plain_result(
            "【群聊内容审核】\n"
            f"启用: {bool(self.config.get('enabled', True))}\n"
            f"模式: {self.config.get('mode', 'local')}\n"
            f"当前群: {gid or '(非群聊)'}\n"
            f"本群在审: {allowed}\n"
            f"群规字数: {len(rules)}\n"
            f"敏感词条数: {words}\n"
            f"模型后端: {(self.config.get('model') or {}).get('backend', 'astrbot')}"
        )

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("mod_reload")
    async def mod_reload(self, event: AstrMessageEvent):
        """重载敏感词与群规缓存"""
        self._refresh_config()
        self.pipeline.reload()
        yield event.plain_result("已重载本地词库与群规缓存。")

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("mod_import")
    async def mod_import(self, event: AstrMessageEvent):
        """导入群规：回复或附带 txt/md/docx/pdf 文件"""
        import astrbot.api.message_components as Comp

        gid = str(event.message_obj.group_id or "")
        if not gid:
            yield event.plain_result("请在群内使用该指令。")
            return

        file_path: Path | None = None
        # 当前消息中的文件/图片以外的 File 段
        for seg in event.message_obj.message or []:
            if isinstance(seg, Comp.File):
                # File 组件字段因版本可能不同
                fp = getattr(seg, "file", None) or getattr(seg, "path", None)
                if fp:
                    file_path = Path(str(fp))
                    break

        if file_path is None:
            yield event.plain_result(
                "请发送：/mod_import 并附带群规文件（txt/md/docx/pdf），"
                "或先发文件再引用回复 /mod_import。\n"
                f"支持后缀: {', '.join(sorted(SUPPORTED_SUFFIXES))}"
            )
            return

        if not file_path.exists():
            yield event.plain_result(f"找不到文件: {file_path}")
            return

        try:
            out = import_rules_file(gid, file_path)
            self.pipeline.local.invalidate_group(gid)
            self.pipeline.reload()
            yield event.plain_result(f"群规已导入并解析为文本：{out.name}")
        except Exception as e:
            logger.error(f"[群聊审核] 导入群规失败: {e}")
            yield event.plain_result(f"导入失败: {e}")
