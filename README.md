# astrbot_plugin_group_moderation

AstrBot 群聊内容审核插件：按群规与敏感词做**本地判定**，可选 **AstrBot Provider** 或**自定义 OpenAI 兼容 API**。首版只审文本；协议优先 OneBot v11（SnowLuma 等）。

## 功能

- 监听全部群聊文本消息（可按群白/黑名单）
- 导入群规：`txt` / `md` / `docx` / `pdf`
- 判定模式：`local` / `model` / `hybrid`
- 处置：警告 / 撤回 / 禁言 / 踢人（标准 OneBot Action）
- 不依赖百度等内容审核云服务

## 安装

1. 将本仓库放到 AstrBot `data/plugins/astrbot_plugin_group_moderation`
2. WebUI 安装依赖或确保已安装 `requirements.txt`
3. 插件配置中把目标群号加入白名单
4. 配置敏感词，并用 `/mod_import` 导入群规
5. 机器人需具备群管权限（撤回/禁言）

## SnowLuma

AstrBot 开 OneBot v11 反向 WS；SnowLuma 作为 WS 客户端连入即可。插件只依赖 OneBot 标准动作，不绑定 NapCat。

## 配置要点

| 项 | 说明 |
|---|---|
| `mode` | `local` 仅本地；`model` 仅模型；`hybrid` 本地命中即违规，否则再问模型 |
| `model.backend` | `astrbot` 用已配置 Provider；`custom` 用 Base URL + Key |
| `divide_group` | 默认白名单，未加入的群不审 |
| `actions.on_violate` | `warn` / `delete` / `mute` / `kick` |

敏感词与解析后的群规保存在 AstrBot `data/plugin_data/astrbot_plugin_group_moderation/`，更新插件不会丢。

## 指令（AstrBot 管理员）

| 指令 | 说明 |
|---|---|
| `/mod_status` | 查看当前群审核状态 |
| `/mod_reload` | 重载词库与群规缓存 |
| `/mod_import` | 附带或发送群规文件后导入 |

## 开发

- 作者：Jian Project Center
- 仓库：https://github.com/Jian-Project-Center/astrbot_plugin_group_moderation
- 许可：见 LICENSE（若未附带则保留版权声明）

## 路线图

- [ ] 完善文件导入（引用消息取文件、下载 URL）
- [ ] 违规计数与梯度处罚
- [ ] 图片 OCR
- [ ] QQ 官方机器人群管适配
