# astrbot_plugin_group_moderation

AstrBot 群聊内容审核：群规 + 敏感词本地判定，可选 AstrBot Provider / 自定义 OpenAI 兼容 API。协议优先 OneBot v11（SnowLuma）。

仓库：https://github.com/Jian-Project-Center/astrbot_plugin_group_moderation

## 功能

- 逐条审核群聊文本（白/黑名单，支持群号或完整 UMO/SID）
- 默认按群规做模型严审：仅确认无误的违规才提示并通知群管理，保留聊天记录；平时不启用违禁词拦截
- 群规：txt / md / docx / pdf 或粘贴写入
- 内置常用违禁词（含开源词库筛选：广告/博彩/诈骗/违禁/低俗/辱骂/盼震/暴恐涉枪/英文）；模式：本地 / 模型 / 混合（混合默认：本地命中后交 AstrBot Provider 复核，减少误杀）
- WebUI：dashboard / rules / words

## SID / UMO

```text
/审核会话
```

`/审核开启` 会同时写入群号与当前 UMO。

## 指令（AstrBot 管理员）

| 指令 | 说明 |
|---|---|
| `/审核会话` | 查看本群 SID/UMO |
| `/审核帮助` | 全部指令 |
| `/审核状态` | 状态 |
| `/审核模式` | 本地 / 模型 / 混合 |
| `/审核开启` `/审核关闭` | 本群启停 |
| `/审核导入群规` `/审核群规` `/审核写群规` | 群规 |
| `/审核加词` `/审核删词` `/审核词表` | 敏感词 |
| `/审核词库` | 导入预设（广告/博彩/诈骗/违禁/低俗/辱骂/盼震/英文） |
| `/审核清违规` | 清违规计数 |
| `/审核测AI` | 测试模型判定（可选附样例句） |
| `/审核重载` | 重载缓存 |

## 违禁词

- WebUI：插件详情 → words
- `/审核词库`（`/审核词库 列表` 查看包；默认导入广告+博彩+诈骗+违禁+低俗）

## 许可

MIT © Jian Project Center
