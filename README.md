# astrbot_plugin_group_moderation

AstrBot 群聊内容审核：群规 + 敏感词本地判定，可选 AstrBot Provider / 自定义 OpenAI 兼容 API。协议优先 OneBot v11（SnowLuma）。

仓库：https://github.com/Jian-Project-Center/astrbot_plugin_group_moderation

## 功能

- 逐条审核群聊文本（白/黑名单，支持**群号或完整 UMO/SID**）
- 群规：`txt` / `md` / `docx` / `pdf` 或粘贴写入
- 内置常用违禁词（广告引流 / 博彩 / 诈骗 / 违禁交易 / 低俗；辱骂为可选包）
- 模式：`local` / `model` / `hybrid`
- 处置：警告 / 撤回 / 禁言 / 踢人 + 违规升级
- 违规通知按 **SID/UMO** 发送（兼容旧群号字段）
- WebUI：`dashboard` / `rules` / **`words`（违禁词填写）**

## SID / UMO

在目标群发送：

```text
/mod_sid
```

把输出的 `UMO/SID` 填进：

- 插件配置 → 分群控制 → 群号/会话 SID 列表
- 插件配置 → 管理通知 → 通知会话 SID（可用 `origin` 表示当前群）

`/mod_group_on` 会同时写入群号与当前 UMO。

## 违禁词

- 首次启动（或词库为空）会从模板写入默认词库
- WebUI：插件详情 → **`words`**
  - 批量粘贴（一行一个）
  - 分类预设一键导入
  - 全局 / 指定群范围
  - 搜索删除、覆盖写入
- 指令：`/mod_word_preset`（`list` 查看包名；默认导入广告+博彩+诈骗+违禁+低俗）

## WebUI

AstrBot ≥ 4.5.7：插件详情 → `dashboard` / `rules` / `words`。

## 指令（AstrBot 管理员）

| 指令 | 说明 |
|---|---|
| `/mod_sid` | 查看本群 SID/UMO |
| `/mod_help` | 全部指令 |
| `/mod_status` | 状态（含 UMO） |
| `/mod_mode` | local / model / hybrid |
| `/mod_group_on` `/mod_group_off` | 本群启停 |
| `/mod_import` `/mod_rules` `/mod_rules_set` | 群规 |
| `/mod_word_*` | 敏感词增删列表 |
| `/mod_word_preset` | 导入常用违禁词预设 |
| `/mod_clear_violations` | 清违规计数 |
| `/mod_reload` | 重载缓存 |

## 许可

MIT © Jian Project Center
