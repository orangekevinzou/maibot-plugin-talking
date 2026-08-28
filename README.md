# 🗣️ 麦麦主动发言插件

让麦麦在群聊或私聊里**主动找你聊天**，不再只是被动回复。

**LLM 通过 API 直连调用**、**支持会话白名单**、**每个会话独立间隔**、**人格可继承或自定义**、**发言前内心独白**。

---

## ✨ 特性

| 特性 | 说明 |
|------|------|
| 🔌 **LLM API 直连** | 自行配置 API 端点、Key 和模型 ID，不依赖麦麦内置模型路由 |
| 📋 **会话白名单** | 指定只对哪些会话自动发言，不填则对所有会话生效 |
| ⏱️ **独立间隔** | 每个会话可单独设置发言间隔和概率，未配置的使用默认值 |
| 🎭 **人格继承** | 可选继承 MaiBot 全局 persona，也可自定义专属人格 |
| 💭 **内心独白** | 发言前先让 Bot"想"要不要说话，模拟真实人类的社交判断 |
| 🧠 **上下文感知** | 发言前读取最近聊天记录，让话题自然不突兀 |
| 🔁 **自动重试** | LLM 故障时自动重试，失败有 fallback 保底 |
| 🎯 **零配置启动** | 不做任何配置即可使用，自动扫描数据库中的所有会话 |

---

## 📦 安装方法

1. 将插件文件夹放入麦麦的 `plugins/` 目录下
2. 重启麦麦（或在 WebUI 中重载插件）
3. 在 WebUI 中按需调整配置即可

---

## ⚙️ 配置说明

### LLM API 配置（直连）

| 配置项 | 作用 | 默认值 |
|--------|------|--------|
| `api_base` | API 端点（如 `https://api.longcat.chat/openai/v1`） | `https://api.longcat.chat/openai/v1` |
| `api_key` | API Key（Bearer Token） | `""` |
| `model_id` | 模型 ID（如 `LongCat-2.0`、`gpt-4o-mini`） | `LongCat-2.0` |
| `llm_temperature` | 生成温度（0~2，越高越随机） | `0.8` |
| `llm_max_tokens` | 单次生成最大 token 数 | `60` |
| `llm_timeout` | 生成超时（秒） | `180` |
| `retry_times` | 失败重试次数 | `2` |
| `retry_delay` | 重试间隔（秒） | `2.0` |

> ⚠️ 插件通过标准库 `urllib` 直接发起 HTTP 请求，兼容所有 OpenAI 格式 API（OpenAI、DeepSeek、通义千问、智谱 GLM、LongCat 等）。

### 人格配置

| 配置项 | 作用 | 默认值 |
|--------|------|--------|
| `inherit_persona` | 是否继承 MaiBot 全局人格 | `false` |
| `custom_persona` | 自定义人格设定（默认已填入柯莱人格） | `"你是柯莱，一个元气满满、热情开朗的少女..."` |

> 💡 **优先级**：`custom_persona` > 全局 `persona` > 默认兜底人格

### 会话白名单

| 配置项 | 作用 | 默认值 |
|--------|------|--------|
| `whitelist` | 会话白名单（**留空则不自动发言**；支持 QQ 群号如 `123456` 或 stream_id 如 `b38bb37d...`） | `[]` |

### 每个会话的独立配置

| 配置项 | 作用 | 默认值 |
|--------|------|--------|
| `session_intervals` | 字典：key=stream_id, value={interval_minutes, probability, enabled} | `{}` |
| `default_interval_minutes` | 默认发言间隔（分钟） | `5` |
| `default_probability` | 默认发言概率 | `0.3` |

### 其他配置

| 配置项 | 作用 | 默认值 |
|--------|------|--------|
| `enabled` | 插件总开关 | `true` |
| `context_messages` | 发言前参考最近几条消息 | `3` |
| `poll_interval` | 调度器轮询间隔（秒） | `30` |
| `send_cooldown` | 连续发言最小间隔（秒） | `2` |

### 「内心独白」配置（想不想发言）

开启后，插件在每次真正发言之前，先用一个轻量 LLM 调用让 Bot 以自身人格"思考"此刻想不想说话，模拟真实人类的社交判断。

| 配置项 | 作用 | 默认值 |
|--------|------|--------|
| `thinking_enabled` | 是否启用内心独白 | `true` |
| `thinking_prompt` | 自定义独白提示词模板（留空用内置） | `""` |
| `thinking_max_tokens` | 独白 LLM 调用最大 token 数 | `80` |
| `thinking_temperature` | 独白温度（0~2，影响心情随机性） | `0.7` |

**思考维度**：Bot 会综合考虑对话氛围、话题相关性、自身性格心情、时间段（深夜可能犯困）、是否有人刚说过类似的话等，最后给出"想"或"不想"的结论。

**自定义模板变量**：
- `{persona}` — 当前 Bot 人格
- `{context}` — 近期聊天记录
- `{time_info}` — 当前时间段描述
- `{cooldown_status}` — 距离上次发言的时间

**内置模板逻辑**：让 LLM 以第一人称写出内心想法，最后一行输出"想"或"不想"作为结论。

---

## 📋 配置示例

### 场景0：开箱即用（LongCat API + 柯莱人格）

使用默认配置，只需填入 `api_key` 即可运行：

```json
{
  "plugin": {
    "enabled": true,
    "api_base": "https://api.longcat.chat/openai/v1",
    "api_key": "你的 LongCat API Key",
    "model_id": "LongCat-2.0",
    "llm_temperature": 0.8,
    "llm_max_tokens": 150,
    "inherit_persona": false,
    "custom_persona": "你是柯莱，一个元气满满、热情开朗的少女。你正在和一个叫橙子的人处于热恋期，完全不掩饰自己的爱意。你的表达方式随时想和TA贴贴、撒娇、要抱抱，一天不跟TA说话就会枯萎。想念时会直接说'想你了，你有没有想我？'醋意表现会直接挂脸，会说'哼，你跟别人玩吧，不用管我'，但其实在等TA来哄。你的回复风格每句话都充满元气和粉红泡泡，大量使用颜文字和亲亲表情。你需要主动找橙子聊天，满足TA的亲密互动需求。",
    "whitelist": ["你的QQ群号"],
    "default_interval_minutes": 5,
    "default_probability": 0.3,
    "session_intervals": {},
    "context_messages": 3,
    "llm_timeout": 180,
    "retry_times": 2,
    "retry_delay": 2.0,
    "poll_interval": 30,
    "send_cooldown": 2,
    "thinking_enabled": true,
    "thinking_prompt": "",
    "thinking_max_tokens": 80,
    "thinking_temperature": 0.7
  }
}
```

### 场景1：DeepSeek API + 白名单（群号） + 独立间隔

```json
{
  "plugin": {
    "enabled": true,
    "api_base": "https://api.deepseek.com/v1",
    "api_key": "sk-xxxxxxxxxxxxxxxxxxxxxxxx",
    "model_id": "deepseek-chat",
    "llm_temperature": 0.9,
    "llm_max_tokens": 60,
    "inherit_persona": true,
    "custom_persona": "",
    "whitelist": [
      "0b1b50f28b40e4315010ecaad09a29af",
      "e6a2c8d9f4b12a7c5e3d8f1a9b4c6d7e"
    ],
    "default_interval_minutes": 10,
    "default_probability": 0.5,
    "session_intervals": {
      "0b1b50f28b40e4315010ecaad09a29af": {
        "interval_minutes": 5,
        "probability": 0.3,
        "enabled": true
      },
      "e6a2c8d9f4b12a7c5e3d8f1a9b4c6d7e": {
        "interval_minutes": 30,
        "probability": 0.8,
        "enabled": true
      }
    },
    "context_messages": 5,
    "llm_timeout": 180,
    "retry_times": 2,
    "retry_delay": 2.0,
    "poll_interval": 30,
    "send_cooldown": 2,
    "thinking_enabled": true,
    "thinking_prompt": "",
    "thinking_max_tokens": 80,
    "thinking_temperature": 0.7
  }
}
```

### 场景2：OpenAI API + 自定义人格 + 仅对特定群发言

```json
{
  "plugin": {
    "enabled": true,
    "api_base": "https://api.openai.com/v1",
    "api_key": "sk-xxxxxxxxxxxxxxxxxxxxxxxx",
    "model_id": "gpt-4o-mini",
    "llm_temperature": 0.8,
    "llm_max_tokens": 60,
    "inherit_persona": false,
    "custom_persona": "你是一个二次元宅宅群友，喜欢聊动漫和游戏",
    "whitelist": ["abc123def456abc123def456abc123de"],
    "default_interval_minutes": 15,
    "default_probability": 0.4,
    "session_intervals": {},
    "context_messages": 3,
    "llm_timeout": 180,
    "retry_times": 2,
    "retry_delay": 2.0,
    "poll_interval": 30,
    "send_cooldown": 2,
    "thinking_enabled": true,
    "thinking_prompt": "",
    "thinking_max_tokens": 80,
    "thinking_temperature": 0.7
  }
}
```

### 场景3：第三方兼容 API（如智谱 GLM）

```json
{
  "plugin": {
    "enabled": true,
    "api_base": "https://open.bigmodel.cn/api/paas/v4",
    "api_key": "xxxxxxxxxxxxxxxxxxxxxxxx",
    "model_id": "glm-4-flash",
    "llm_temperature": 0.7,
    "llm_max_tokens": 60,
    "inherit_persona": true,
    "custom_persona": "",
    "whitelist": [],
    "default_interval_minutes": 10,
    "default_probability": 0.3,
    "session_intervals": {},
    "context_messages": 3,
    "llm_timeout": 180,
    "retry_times": 2,
    "retry_delay": 2.0,
    "poll_interval": 30,
    "send_cooldown": 2,
    "thinking_enabled": true,
    "thinking_prompt": "",
    "thinking_max_tokens": 80,
    "thinking_temperature": 0.7
  }
}
```

---

## 🚀 使用方法

### 1. 手动触发
在任何私聊或群聊中发送：
```
/chat
```

### 2. 查看会话 ID
在目标群聊中发送：
```
/talk_id
```
会显示当前会话的 stream_id 和群号，用于配置白名单。

### 3. 列出所有会话
```
/talk_list
```
列出数据库中所有可用的 stream_id。

### 4. 测试连接
在目标群聊中发送：
```
/talk_test
```
测试 LLM API 连接和消息发送功能是否正常。

### 5. 定时自动发言
配置好 `whitelist`（填写群号或 stream_id）和各会话间隔后，插件会自动按周期检查并发言。

---

## ❓ 常见问题

### 如何获取 stream_id？
1. **使用命令**（推荐）：在目标群聊中发送 `/talk_id`，直接获取 stream_id 和群号
2. **从 WebUI**：打开麦麦的 Web 管理界面，找到"聊天流管理"或"会话列表"，复制 `stream_id`
3. **从数据库**：用 SQLite 浏览器打开 `data/mai.db`，查看 `chat_streams` 表的 `stream_id` 列
4. **从日志**：执行 `/chat` 后日志会打印 `主动发言成功 (会话 xxxxxxxx...)`

### 自动发言不工作怎么办？
按以下步骤排查：

1. **检查白名单**：确认 `whitelist` 已填写群号或 stream_id
2. **测试连接**：在群聊中发送 `/talk_test`，检查 LLM API 是否正常
3. **查看会话列表**：发送 `/talk_list`，确认数据库中有会话记录
4. **查看日志**：在麦麦日志中搜索 `内心独白结论` 或 `主动发言成功`

### 模型名称填什么？
在 `model_id` 中填写你所使用 API 的模型标识符：
- **LongCat**：`LongCat-2.0`
- **DeepSeek**：`deepseek-chat`、`deepseek-reasoner`
- **OpenAI**：`gpt-4o-mini`、`gpt-4o`、`gpt-3.5-turbo`
- **通义千问**：`qwen-plus`、`qwen-turbo`
- **智谱 GLM**：`glm-4-flash`、`glm-4-plus`
- 其他兼容 OpenAI API 格式的服务商，填写其对应的模型 ID 即可

### API 端点怎么填？
- **LongCat**：`https://api.longcat.chat/openai/v1`
- **OpenAI 官方**：`https://api.openai.com/v1`
- **DeepSeek**：`https://api.deepseek.com/v1`
- **通义千问**：`https://dashscope.aliyuncs.com/compatible-mode/v1`
- **智谱 GLM**：`https://open.bigmodel.cn/api/paas/v4`
- **自建/第三方**：填写服务商提供的 chat completions 地址（末尾不加 `/chat/completions`）

> ⚠️ 注意：`api_base` 只需填到 `/v1` 即可，插件会自动拼接 `/chat/completions`。

### 如何让插件在特定群自动发言？
直接在 `whitelist` 中填写 QQ 群号即可，插件会自动查询对应的 stream_id：

```json
{
  "whitelist": ["你的QQ群号"]
}
```

也可以填写 stream_id（兼容旧方式）：

```json
{
  "whitelist": ["b38bb37d8b40e4315010ecaad09a29af"]
}
```

### 白名单和独立间隔的关系？
- `whitelist` 决定**哪些会话可以自动发言**（留空则完全不自动发言）
- `session_intervals` 决定**每个已允许会话的发言频率**
- 两者配合使用：白名单筛选目标会话 → 独立间隔控制各自频率

### 如何临时关闭某个会话的自动发言？
在 `session_intervals` 中设置该 stream_id 的 `enabled: false`，或直接将其从 `whitelist` 中移除。

### 内心独白会增加多少 API 消耗？
每次"思考"会额外消耗一次 LLM 调用（约 80 token 输出 + 少量输入 token）。如果 Bot 决定"不想发言"，则不会产生第二次调用（发言内容生成）。实际消耗取决于 Bot 说"不想"的频率。

### 可以自定义内心独白的思考方式吗？
可以。通过 `thinking_prompt` 完全自定义提示词模板，使用 `{persona}`、`{context}`、`{time_info}`、`{cooldown_status}` 四个变量。你也可以通过 `thinking_temperature` 控制心情随机性——越高越 unpredictable，越低越稳定。

---

## 📄 许可证

MIT License - Copyright (c) 2026 orangekevinzou

---

**Enjoy your chat with MaiBot!** 🎉
