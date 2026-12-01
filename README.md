# astrbot_plugin_group_moderation

AstrBot 群聊内容审核插件：按群规与敏感词做**本地判定**，可选 **AstrBot Provider** 或**自定义 OpenAI 兼容 API**。首版只审文本；协议优先 OneBot v11（SnowLuma 等）。

## 功能

- 监听全部群聊文本消息（可按群白/黑名单）
- 导入群规：`txt` / `md` / `docx` / `pdf`（附件或直链）
- 判定模式：`local` / `model` / `hybrid`
- 处置：警告 / 撤回 / 禁言 / 踢人（标准 OneBot Action）
- 违规计数升级（窗口内多次 → 禁言 / 踢出）
- 敏感词增删查指令
- 不依赖百度等内容审核云服务

## 安装

1. 将本仓库放到 AstrBot `data/plugins/astrbot_plugin_group_moderation`
2. 安装 `requirements.txt` 依赖
3. 插件配置：把目标群号加入白名单，选择模式
4. `/mod_word_add` 加敏感词，`/mod_import` 导入群规
5. 机器人需具备群管权限

也可直接从 GitHub 安装：

`https://github.com/Jian-Project-Center/astrbot_plugin_group_moderation`

## SnowLuma

AstrBot 开 OneBot v11 反向 WS；SnowLuma 作为 WS 客户端连入。插件只依赖 OneBot 标准动作。

## 配置要点

| 项 | 说明 |
|---|---|
| `mode` | `local` / `model` / `hybrid` |
| `model.backend` | `astrbot` 或 `custom` |
| `divide_group` | 默认白名单 |
| `actions.on_violate` | `warn` / `delete` / `mute` / `kick` |
| `actions.escalation` | 窗口内次数升级禁言/踢出 |

数据目录：`data/plugin_data/astrbot_plugin_group_moderation/`（更新插件不丢）。

## 指令（AstrBot 管理员）

| 指令 | 说明 |
|---|---|
| `/mod_help` | 帮助 |
| `/mod_status` | 状态 |
| `/mod_reload` | 重载缓存 |
| `/mod_import` | 导入群规文件或直链 |
| `/mod_word_add` | 添加敏感词 |
| `/mod_word_del` | 删除敏感词 |
| `/mod_word_list` | 列出敏感词 |

## 路线图

- [x] 文件/直链导入群规
- [x] 敏感词管理指令
- [x] 违规计数与梯度处罚
- [ ] 引用消息取文件更稳
- [ ] 图片 OCR
- [ ] QQ 官方机器人群管适配

## 许可

MIT © Jian Project Center
