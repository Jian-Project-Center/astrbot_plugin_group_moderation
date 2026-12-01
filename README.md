# astrbot_plugin_group_moderation

AstrBot 群聊内容审核：群规 + 敏感词本地判定，可选 AstrBot Provider / 自定义 OpenAI 兼容 API。首版审文本；协议优先 OneBot v11（SnowLuma 等）。

仓库：https://github.com/Jian-Project-Center/astrbot_plugin_group_moderation

## 功能

- 逐条审核群聊文本（白/黑名单）
- 群规导入：`txt` / `md` / `docx` / `pdf`（附件、直链、**引用文件消息**）或 `/mod_rules_set` 粘贴
- 模式：`local` / `model` / `hybrid`（可关「未命中也调模型」省费用）
- 处置：警告 / 撤回 / 禁言 / 踢人 + 窗口内违规升级
- 豁免：AstrBot 管理员、QQ 群主/管理、指定 QQ、机器人自身
- 指令开关本群审核名单、切换模式、清违规计数

## 安装

1. 放入 `data/plugins/astrbot_plugin_group_moderation` 或用 GitHub 地址安装  
2. 安装 `requirements.txt`  
3. `/mod_group_on` 启用本群 → `/mod_word_add` → `/mod_import` 或 `/mod_rules_set`  
4. Bot 需群管权限  

## SnowLuma

AstrBot 反向 WS 服务端；SnowLuma WS 客户端连入。动作使用标准 OneBot，不绑 NapCat。

## 指令（AstrBot 管理员）

| 指令 | 说明 |
|---|---|
| `/mod_help` | 帮助 |
| `/mod_status` | 状态 |
| `/mod_mode local / model / hybrid` | 切换模式并保存 |
| `/mod_group_on` / `/mod_group_off` | 本群启停审核 |
| `/mod_reload` | 重载缓存 |
| `/mod_import` | 附件/直链/引用导入群规 |
| `/mod_rules` | 预览群规 |
| `/mod_rules_set` | 粘贴写入群规 |
| `/mod_word_add/del/list` | 敏感词 |
| `/mod_clear_violations` | 清违规计数 |

## 配置摘要

| 项 | 说明 |
|---|---|
| `mode` | local / model / hybrid |
| `model.backend` | astrbot / custom |
| `model.hybrid_on_miss` | hybrid 下本地未命中是否仍调模型 |
| `exempt.qq_group_admins` | 豁免 QQ 群主/管理 |
| `actions.escalation` | 次数升级禁言/踢出 |

数据：`data/plugin_data/astrbot_plugin_group_moderation/`

## 路线图

- [x] 引用消息取文件
- [x] 群规文本直写 / 预览
- [x] QQ 群管豁免、本群启停
- [x] 违规计数清理
- [ ] 图片 OCR
- [ ] QQ 官方机器人群管适配

## 许可

MIT © Jian Project Center
