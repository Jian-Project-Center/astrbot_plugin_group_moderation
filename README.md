# astrbot_plugin_group_moderation

AstrBot 群聊内容审核：群规 + 敏感词本地判定，可选 AstrBot Provider / 自定义 OpenAI 兼容 API。协议优先 OneBot v11（SnowLuma）。

仓库：https://github.com/Jian-Project-Center/astrbot_plugin_group_moderation

## 功能

- 逐条审核群聊文本（白/黑名单）
- 群规：`txt` / `md` / `docx` / `pdf`（附件、直链、引用）或粘贴写入
- 模式：`local` / `model` / `hybrid`
- 处置：警告 / 撤回 / 禁言 / 踢人 + 违规升级
- **WebUI 可视化视图**（仪表盘 / 群规词库）

## WebUI

在 AstrBot 管理面板 → 插件 → 本插件详情中打开：

| 视图 | 说明 |
|---|---|
| `dashboard` | 总开关、模式、启用群、近期违规 |
| `rules` | 群规编辑/上传、敏感词管理 |

需 AstrBot **≥ 4.5.7**（插件可视化视图）。重载插件后生效。

## 安装

1. 放入 `data/plugins/astrbot_plugin_group_moderation` 或 GitHub 安装  
2. 安装 `requirements.txt`  
3. WebUI 打开仪表盘，加入群号；或 `/mod_group_on`  
4. 在「群规与敏感词」页上传/编辑规则  

## 指令（AstrBot 管理员）

`/mod_help` 查看全部指令；与 WebUI 能力对应，可双轨使用。

## 许可

MIT © Jian Project Center
