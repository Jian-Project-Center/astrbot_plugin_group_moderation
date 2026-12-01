# -*- coding: utf-8 -*-
"""AstrBot 插件 WebUI API。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from astrbot.api import AstrBotConfig, logger
from astrbot.api.star import Context
from astrbot.api.web import error_response, json_response, request

from .group_list import set_group_enabled
from .paths import PLUGIN_NAME, plugin_data_dir, rules_dir
from .pipeline import ModerationPipeline
from .rules_import import (
    SUPPORTED_SUFFIXES,
    import_rules_file,
    load_group_rules_text,
    save_rules_text,
)
from .word_presets import list_presets, words_for_presets
from .words_admin import (
    add_words,
    list_words,
    list_words_detail,
    parse_words_text,
    remove_words,
    replace_words,
)


class WebApiRegistrar:
    def __init__(
        self,
        context: Context,
        config: AstrBotConfig,
        pipeline: ModerationPipeline,
    ) -> None:
        self.context = context
        self.config = config
        self.pipeline = pipeline
        self._register()

    def _sync(self) -> None:
        self.pipeline.sync_config(dict(self.config))

    def _register(self) -> None:
        p = PLUGIN_NAME
        routes: list[tuple[str, Any, list[str], str]] = [
            (f"/{p}/overview", self.overview, ["GET"], "概览"),
            (f"/{p}/groups/set", self.groups_set, ["POST"], "启停群审核"),
            (f"/{p}/mode", self.set_mode, ["POST"], "切换模式"),
            (f"/{p}/model/config", self.set_model_config, ["POST"], "模型配置"),
            (f"/{p}/reload", self.reload, ["POST"], "重载缓存"),
            (f"/{p}/enabled", self.set_enabled, ["POST"], "总开关"),
            (f"/{p}/violations", self.violations, ["GET"], "违规列表"),
            (f"/{p}/violations/clear", self.violations_clear, ["POST"], "清违规"),
            (f"/{p}/rules", self.get_rules, ["GET"], "读群规"),
            (f"/{p}/rules/save", self.save_rules, ["POST"], "写群规"),
            (f"/{p}/rules/import/<group_id>", self.import_rules, ["POST"], "上传群规"),
            (f"/{p}/rules/groups", self.rules_groups, ["GET"], "已有群规群列表"),
            (f"/{p}/words", self.get_words, ["GET"], "敏感词列表"),
            (f"/{p}/words/add", self.words_add, ["POST"], "加敏感词"),
            (f"/{p}/words/del", self.words_del, ["POST"], "删敏感词"),
            (f"/{p}/words/replace", self.words_replace, ["POST"], "覆盖敏感词"),
            (f"/{p}/words/presets", self.words_presets, ["GET"], "违禁词预设包"),
            (f"/{p}/words/import_preset", self.words_import_preset, ["POST"], "导入预设违禁词"),
        ]
        for route, handler, methods, desc in routes:
            try:
                self.context.register_web_api(route, handler, methods, desc)
            except Exception as e:
                logger.error(f"[群聊审核] 注册 WebAPI 失败 {route}: {e}")

    async def overview(self):
        self._sync()
        cfg = self.config
        divide = cfg.get("divide_group") or {}
        actions = cfg.get("actions") or {}
        esc = actions.get("escalation") or {}
        model = cfg.get("model") or {}
        words = list_words(None)
        rules_root = plugin_data_dir() / "rules"
        group_dirs = []
        if rules_root.exists():
            group_dirs = sorted(
                [p.name for p in rules_root.iterdir() if p.is_dir() and p.name.isdigit()]
            )
        window = int(esc.get("window_seconds", 3600) or 3600)
        viol = self.pipeline.violations.list_entries(window_seconds=window, limit=20)
        return json_response(
            {
                "enabled": bool(cfg.get("enabled", True)),
                "mode": cfg.get("mode", "local"),
                "divide_method": divide.get("block_method", "whitelist"),
                "control_list": [
                    str(i).strip()
                    for i in (divide.get("control_list") or [])
                    if str(i).strip()
                ],
                "word_count": len(words),
                "rules_groups": group_dirs,
                "model_backend": model.get("backend", "astrbot"),
                "hybrid_on_miss": bool(model.get("hybrid_on_miss", False)),
                "hybrid_confirm_hit": bool(model.get("hybrid_confirm_hit", True)),
                "provider_id": str(model.get("provider_id") or ""),

                "on_violate": actions.get("on_violate", "delete"),
                "mute_duration": int(actions.get("mute_duration", 600) or 600),
                "escalation": {
                    "enabled": bool(esc.get("enabled", True)),
                    "window_seconds": window,
                    "mute_threshold": int(esc.get("mute_threshold", 3) or 0),
                    "kick_threshold": int(esc.get("kick_threshold", 5) or 0),
                },
                "violations": viol,
                "data_dir": str(plugin_data_dir()),
                "supported_suffixes": sorted(SUPPORTED_SUFFIXES),
                "notice_enabled": bool((cfg.get("notice") or {}).get("enabled")),
                "notify_sessions": [
                    str(x).strip()
                    for x in ((cfg.get("notice") or {}).get("notify_sessions") or [])
                    if str(x).strip()
                ],
            }
        )

    async def groups_set(self):
        payload = await request.json(default={})
        gid = str(payload.get("group_id") or "").strip()
        if not gid:
            return error_response("缺少 group_id", status_code=400)
        enabled = bool(payload.get("enabled", True))
        msg = set_group_enabled(self.config, gid, enabled)
        self._sync()
        return json_response({"ok": True, "message": msg})

    async def set_mode(self):
        payload = await request.json(default={})
        mode = str(payload.get("mode") or "").strip().lower()
        if mode not in {"local", "model", "hybrid"}:
            return error_response("mode 须为 local/model/hybrid", status_code=400)
        self.config["mode"] = mode
        if hasattr(self.config, "save_config"):
            self.config.save_config()
        self._sync()
        return json_response({"ok": True, "mode": mode})


    async def set_model_config(self):
        payload = await request.json(default={})
        model = dict(self.config.get("model") or {})
        if "backend" in payload:
            backend = str(payload.get("backend") or "").strip().lower()
            if backend not in {"astrbot", "custom"}:
                return error_response("backend 须为 astrbot/custom", status_code=400)
            model["backend"] = backend
        if "provider_id" in payload:
            model["provider_id"] = str(payload.get("provider_id") or "").strip()
        if "custom_base_url" in payload:
            model["custom_base_url"] = str(payload.get("custom_base_url") or "").strip()
        if "custom_api_key" in payload:
            model["custom_api_key"] = str(payload.get("custom_api_key") or "").strip()
        if "custom_model" in payload:
            model["custom_model"] = str(payload.get("custom_model") or "").strip()
        if "hybrid_confirm_hit" in payload:
            model["hybrid_confirm_hit"] = bool(payload.get("hybrid_confirm_hit"))
        if "hybrid_on_miss" in payload:
            model["hybrid_on_miss"] = bool(payload.get("hybrid_on_miss"))
        self.config["model"] = model
        if hasattr(self.config, "save_config"):
            self.config.save_config()
        self._sync()
        return json_response({"ok": True, "model": model})

    async def set_enabled(self):
        payload = await request.json(default={})
        if "enabled" not in payload:
            return error_response("缺少 enabled", status_code=400)
        self.config["enabled"] = bool(payload.get("enabled"))
        if hasattr(self.config, "save_config"):
            self.config.save_config()
        self._sync()
        return json_response({"ok": True, "enabled": bool(self.config.get("enabled"))})

    async def reload(self):
        self._sync()
        self.pipeline.reload()
        return json_response({"ok": True, "message": "已重载缓存"})

    async def violations(self):
        window = request.query.get("window", 3600, type=int)
        limit = request.query.get("limit", 100, type=int)
        rows = self.pipeline.violations.list_entries(
            window_seconds=window, limit=limit
        )
        return json_response({"items": rows})

    async def violations_clear(self):
        payload = await request.json(default={})
        gid = str(payload.get("group_id") or "").strip()
        uid = str(payload.get("user_id") or "").strip()
        if not gid or not uid:
            return error_response("需要 group_id 与 user_id", status_code=400)
        self.pipeline.violations.clear_user(gid, uid)
        return json_response({"ok": True})

    async def rules_groups(self):
        root = plugin_data_dir() / "rules"
        items = []
        if root.exists():
            for p in sorted(root.iterdir()):
                if not p.is_dir():
                    continue
                rules = p / "rules.txt"
                items.append(
                    {
                        "group_id": p.name,
                        "has_rules": rules.exists(),
                        "rules_chars": (
                            len(rules.read_text(encoding="utf-8", errors="replace"))
                            if rules.exists()
                            else 0
                        ),
                        "has_words": (p / "sensitive_words.txt").exists(),
                    }
                )
        return json_response({"items": items})

    async def get_rules(self):
        gid = str(request.query.get("group_id") or "").strip()
        if not gid:
            return error_response("缺少 group_id", status_code=400)
        text = load_group_rules_text(gid)
        words = list_words(gid)
        return json_response(
            {
                "group_id": gid,
                "text": text,
                "chars": len(text),
                "words": words,
                "word_count": len(words),
            }
        )

    async def save_rules(self):
        payload = await request.json(default={})
        gid = str(payload.get("group_id") or "").strip()
        text = str(payload.get("text") or "")
        if not gid:
            return error_response("缺少 group_id", status_code=400)
        try:
            out = save_rules_text(gid, text)
        except Exception as e:
            return error_response(str(e), status_code=400)
        self.pipeline.local.invalidate_group(gid)
        self.pipeline.reload()
        return json_response({"ok": True, "path": str(out), "chars": len(text.strip())})

    async def import_rules(self, group_id: str = ""):
        form = await request.form()
        files = await request.files()
        gid = str(group_id or form.get("group_id") or "").strip()
        if not gid:
            return error_response("缺少 group_id", status_code=400)
        upload = files.get("file")
        if upload is None:
            return error_response("缺少 file", status_code=400)
        name = Path(getattr(upload, "filename", "") or "rules.bin").name
        suffix = Path(name).suffix.lower()
        if suffix not in SUPPORTED_SUFFIXES:
            return error_response(
                f"不支持的类型 {suffix}，仅 {sorted(SUPPORTED_SUFFIXES)}",
                status_code=400,
            )
        tmp = plugin_data_dir() / "tmp_import"
        tmp.mkdir(parents=True, exist_ok=True)
        dest = tmp / name
        try:
            await upload.save(dest)
            out = import_rules_file(gid, dest)
        except Exception as e:
            logger.error(f"[群聊审核] Web 导入失败: {e}")
            return error_response(str(e), status_code=400)
        self.pipeline.local.invalidate_group(gid)
        self.pipeline.reload()
        preview = load_group_rules_text(gid)[:200]
        return json_response(
            {
                "ok": True,
                "path": str(out),
                "chars": len(load_group_rules_text(gid)),
                "preview": preview,
            }
        )

    async def get_words(self):
        gid = str(request.query.get("group_id") or "").strip() or None
        detail = list_words_detail(gid)
        return json_response(detail)

    async def words_add(self):
        payload = await request.json(default={})
        gid = str(payload.get("group_id") or "").strip() or None
        words = payload.get("words") or []
        text = payload.get("text")
        if text:
            base = list(words) if isinstance(words, list) else []
            words = base + parse_words_text(str(text))
        if isinstance(words, str):
            words = parse_words_text(words)
        if not isinstance(words, list) or not words:
            return error_response("words 不能为空", status_code=400)
        added, path = add_words([str(x) for x in words], group_id=gid)
        self.pipeline.reload()
        return json_response({"ok": True, "added": added, "path": str(path)})

    async def words_del(self):
        payload = await request.json(default={})
        gid = str(payload.get("group_id") or "").strip() or None
        words = payload.get("words") or []
        if isinstance(words, str):
            words = parse_words_text(words)
        if not isinstance(words, list) or not words:
            return error_response("words 不能为空", status_code=400)
        removed, path = remove_words([str(x) for x in words], group_id=gid)
        self.pipeline.reload()
        return json_response({"ok": True, "removed": removed, "path": str(path)})

    async def words_replace(self):
        payload = await request.json(default={})
        gid = str(payload.get("group_id") or "").strip() or None
        words = payload.get("words") or []
        text = payload.get("text")
        if text is not None:
            words = parse_words_text(str(text))
        elif isinstance(words, str):
            words = parse_words_text(words)
        if not isinstance(words, list):
            return error_response("words 格式错误", status_code=400)
        count, path = replace_words([str(x) for x in words], group_id=gid)
        self.pipeline.reload()
        return json_response({"ok": True, "count": count, "path": str(path)})

    async def words_presets(self):
        return json_response({"items": list_presets()})

    async def words_import_preset(self):
        payload = await request.json(default={})
        gid = str(payload.get("group_id") or "").strip() or None
        ids = payload.get("preset_ids") or payload.get("ids") or []
        if isinstance(ids, str):
            ids = [x.strip() for x in ids.replace(",", " ").split() if x.strip()]
        if not isinstance(ids, list) or not ids:
            return error_response("preset_ids 不能为空", status_code=400)
        words = words_for_presets([str(x) for x in ids])
        if not words:
            return error_response("未找到可用预设词条", status_code=400)
        added, path = add_words(words, group_id=gid)
        self.pipeline.reload()
        return json_response(
            {
                "ok": True,
                "added": added,
                "total_in_presets": len(words),
                "path": str(path),
                "preset_ids": ids,
            }
        )
