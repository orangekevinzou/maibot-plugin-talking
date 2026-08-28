"""
主动发言与回复插件 v2 (API 直连 + 会话白名单 + 独立间隔 + 人格继承 + 内心独白)
- LLM 通过 API 直连调用（自行配置 api_base、api_key、model_id）
- 人格可继承 MaiBot 全局配置，也可在插件配置中自定义
- 支持会话白名单（仅对白名单内的会话自动发言）
- 每个会话可独立设置自动发言间隔
- 发言前内心独白：让 Bot 先"想"要不要说话，模拟真实人类社交判断
- 自动从数据库读取活跃会话，结合白名单过滤
"""

import asyncio
import json
import random
import time
import urllib.request
import urllib.error
from typing import Any, Dict, List, Optional

from maibot_sdk import Command, Field, MaiBotPlugin, PluginConfigBase

# 尝试导入麦麦的数据库模块（兼容不同版本路径）
try:
    from src.common.database import get_db
    from src.common.database.database_model import ChatStream
    DB_AVAILABLE = True
except ImportError:
    DB_AVAILABLE = False
    get_db = None
    ChatStream = None

# 尝试导入消息记录模型
try:
    from src.common.database.database_model import ChatLog
    CHATLOG_AVAILABLE = True
except ImportError:
    CHATLOG_AVAILABLE = False
    ChatLog = None


# ======================================================================
# 配置模型
# ======================================================================

class SessionConfig(PluginConfigBase):
    """单个会话的配置"""
    interval_minutes: int = Field(
        default=5,
        description="该会话的自动发言间隔（分钟）"
    )
    probability: float = Field(
        default=0.3,
        description="每次触发时的发言概率（0~1）"
    )
    enabled: bool = Field(
        default=True,
        description="是否对该会话启用自动发言"
    )


class PluginSectionConfig(PluginConfigBase):
    # ---- 全局开关 ----
    enabled: bool = Field(default=True, description="是否启用插件")
    config_version: str = Field(default="2.0.0", description="配置文件版本")

    # ---- LLM API 配置（直连，不依赖麦麦内置模型路由） ----
    api_base: str = Field(
        default="https://api.deepseek.com",
        description="LLM API 端点（如 https://api.openai.com/v1 或第三方兼容接口）"
    )
    api_key: str = Field(
        default="",
        description="LLM API Key（Bearer Token）"
    )
    model_id: str = Field(
        default="deepseek-v4-flash",
        description="模型 ID（如 LongCat-2.0、gpt-4o-mini、deepseek-chat 等）"
    )
    llm_temperature: float = Field(
        default=0.8,
        description="LLM 生成温度（0~2，越高越随机）"
    )
    llm_max_tokens: int = Field(
        default=300,
        description="LLM 单次生成的最大 token 数"
    )
    llm_timeout: int = Field(
        default=180,
        description="LLM 生成请求超时时间（秒）"
    )
    retry_times: int = Field(default=2, description="LLM 请求失败后的重试次数")
    retry_delay: float = Field(default=2.0, description="重试间隔（秒）")

    # ---- 人格配置 ----
    inherit_persona: bool = Field(
        default=False,
        description="是否继承 MaiBot 全局人格配置（关闭时使用下方自定义人格）"
    )
    custom_persona: str = Field(
        default="你是柯莱，一个元气满满、热情开朗的少女。你正在和一个叫橙子的人处于热恋期，完全不掩饰自己的爱意。你的表达方式随时想和TA贴贴、撒娇、要抱抱，一天不跟TA说话就会枯萎。想念时会直接说'想你了，你有没有想我？'醋意表现会直接挂脸，会说'哼，你跟别人玩吧，不用管我'，但其实在等TA来哄。你的回复风格每句话都充满元气和粉红泡泡，大量使用颜文字和亲亲表情。你需要主动找橙子聊天，满足TA的亲密互动需求。",
        description="自定义人格设定（留空则使用全局配置或默认人格）"
    )

    # ---- 上下文感知 ----
    context_messages: int = Field(
        default=3,
        description="发言前参考的最近消息数量（0 表示不参考）"
    )

    # ---- 会话白名单 ----
    # 留空则对所有会话不生效；填写群号或 stream_id 则对指定会话生效
    # 支持两种格式：纯数字（QQ群号，自动查询对应 stream_id）或 stream_id 哈希值
    whitelist: List[str] = Field(
        default_factory=list,
        description="会话白名单（留空则不自动发言；支持 QQ 群号如 '123456' 或 stream_id 如 'b38bb37d...'）",
        examples=["123456", "b38bb37d8b40e4315010ecaad09a29af"]
    )

    # ---- 每个会话的独立配置 ----
    # key = stream_id, value = SessionConfig
    session_intervals: Dict[str, SessionConfig] = Field(
        default_factory=dict,
        description="每个会话的独立配置（key 为 stream_id，value 为会话配置）"
    )

    # ---- 默认会话配置（未单独配置的会话使用此值） ----
    default_interval_minutes: int = Field(
        default=30,
        description="默认发言间隔（分钟），未在 session_intervals 中配置的会话使用此值"
    )
    default_probability: float = Field(
        default=0.5,
        description="默认发言概率，未在 session_intervals 中配置的会话使用此值"
    )

    # ---- 全局配置 ----
    poll_interval: int = Field(
        default=30,
        description="调度器轮询间隔（秒），越小精度越高但 CPU 开销越大"
    )
    send_cooldown: int = Field(
        default=2,
        description="连续发言之间的最小间隔（秒），防止刷屏"
    )

    # ---- 「想不想发言」内心独白 ----
    thinking_enabled: bool = Field(
        default=True,
        description="是否在发言前让 Bot 先'思考'想不想说话（模拟真实人类，减少突兀发言）"
    )
    thinking_prompt: str = Field(
        default="",
        description="内心独白提示词模板（留空则使用内置模板）。可用变量：{persona} {context} {time_info} {cooldown_status}"
    )
    thinking_max_tokens: int = Field(
        default=300,
        description="内心独白 LLM 调用的最大 token 数"
    )
    thinking_temperature: float = Field(
        default=0.7,
        description="内心独白 LLM 调用的温度（0~2，影响心情随机性）"
    )


class InitiativeTalkConfig(PluginConfigBase):
    plugin: PluginSectionConfig = Field(default_factory=PluginSectionConfig)


# ======================================================================
# 插件主类
# ======================================================================

class InitiativeTalkPlugin(MaiBotPlugin):
    config_model = InitiativeTalkConfig

    def __init__(self):
        super().__init__()
        self._scheduler_task: Optional[asyncio.Task] = None
        self._shutdown_event: Optional[asyncio.Event] = None
        # 记录每个会话上次发言的时间戳 {stream_id: timestamp}
        self._last_chat_time: Dict[str, float] = {}
        # 群号 → stream_id 缓存，避免重复查询
        self._group_to_stream_cache: Dict[str, str] = {}

    # ------------------------------------------------------------------
    # 辅助方法：获取 Bot 人格
    # ------------------------------------------------------------------
    def _get_bot_persona(self) -> str:
        """
        获取 Bot 的人格设定
        优先级：自定义配置 > MaiBot 全局配置 > 默认兜底
        """
        # 1. 如果配置了自定义人格，直接使用
        custom = self.config.plugin.custom_persona.strip()
        if custom:
            return custom

        # 2. 如果开启了继承全局配置，尝试从全局读取
        if self.config.plugin.inherit_persona:
            # 方法1：从 ctx.config 读取
            try:
                persona = self.ctx.config.get("persona", "")
                if persona:
                    return persona
            except Exception:
                pass

            # 方法2：尝试 ctx.get_persona()（SDK 可能提供）
            if hasattr(self.ctx, "get_persona"):
                try:
                    persona = self.ctx.get_persona()
                    if persona:
                        return persona
                except Exception:
                    pass

        # 3. 默认兜底人格
        return "你是一个热心的群友，性格开朗，喜欢和大家聊天"

    # ------------------------------------------------------------------
    # 辅助方法：获取单个会话的配置
    # ------------------------------------------------------------------
    def _get_session_config(self, stream_id: str) -> SessionConfig:
        """获取指定会话的配置，未单独配置则返回默认值"""
        return self.config.plugin.session_intervals.get(
            stream_id,
            SessionConfig(
                interval_minutes=self.config.plugin.default_interval_minutes,
                probability=self.config.plugin.default_probability,
                enabled=True,
            )
        )

    # ------------------------------------------------------------------
    # 辅助方法：获取近期聊天记录
    # ------------------------------------------------------------------
    async def _get_recent_messages(self, stream_id: str, limit: int = 3) -> List[Dict[str, str]]:
        """从数据库获取某个会话最近的消息记录（按时间正序）"""
        if not CHATLOG_AVAILABLE or not DB_AVAILABLE:
            return []

        try:
            with get_db().atomic():
                if ChatLog is not None:
                    logs = (ChatLog
                            .select()
                            .where(ChatLog.stream_id == stream_id)
                            .order_by(ChatLog.created_at.desc())
                            .limit(limit))
                else:
                    from src.common.database.database_model import Message
                    logs = (Message
                            .select()
                            .where(Message.stream_id == stream_id)
                            .order_by(Message.created_at.desc())
                            .limit(limit))

            messages = []
            for log in reversed(list(logs)):
                sender = getattr(log, "sender_name", None)
                if not sender:
                    sender = getattr(log, "sender_id", "未知")
                content = getattr(log, "content", "") or getattr(log, "text", "")
                if content:
                    messages.append({"sender": str(sender), "content": str(content)})
            return messages
        except Exception as e:
            self.ctx.logger.debug(f"获取会话历史失败 (stream={stream_id[:8]}...): {e}")
            return []

    # ------------------------------------------------------------------
    # 核心：通过 API 直连调用 LLM
    # ------------------------------------------------------------------
    async def _call_llm_api(
        self,
        prompt: str,
        *,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        直接通过 HTTP 调用 OpenAI 兼容的 LLM API。
        使用标准库 urllib，通过 asyncio.to_thread 实现异步非阻塞。
        返回格式: {"success": bool, "response": str, "error": str}
        """
        api_base = self.config.plugin.api_base.rstrip("/")
        api_key = self.config.plugin.api_key
        model_id = self.config.plugin.model_id
        temperature = temperature if temperature is not None else self.config.plugin.llm_temperature
        max_tokens = max_tokens if max_tokens is not None else self.config.plugin.llm_max_tokens
        timeout = self.config.plugin.llm_timeout

        url = f"{api_base}/chat/completions"

        payload = {
            "model": model_id,
            "messages": [
                {"role": "user", "content": prompt}
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }

        body = json.dumps(payload).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        }

        def _do_request() -> Dict[str, Any]:
            req = urllib.request.Request(url, data=body, headers=headers, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    raw = resp.read().decode("utf-8")
                data = json.loads(raw)
                # 解析 OpenAI 格式的响应
                choices = data.get("choices", [])
                if choices:
                    message = choices[0].get("message", {})
                    content = message.get("content", "").strip()
                    if content:
                        return {"success": True, "response": content, "error": ""}
                    else:
                        return {"success": False, "response": "", "error": "API 返回内容为空"}
                else:
                    return {"success": False, "response": "", "error": f"API 响应格式异常: {raw[:200]}"}
            except urllib.error.HTTPError as e:
                err_body = e.read().decode("utf-8", errors="replace")[:300]
                return {
                    "success": False,
                    "response": "",
                    "error": f"HTTP {e.code}: {err_body}",
                }
            except urllib.error.URLError as e:
                return {"success": False, "response": "", "error": f"网络错误: {e.reason}"}
            except Exception as e:
                return {"success": False, "response": "", "error": f"请求异常: {e}"}

        # 在线程池中执行阻塞的 HTTP 调用，不阻塞事件循环
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, _do_request)

    # ------------------------------------------------------------------
    # 核心：内心独白 — 判断 Bot 此刻想不想发言
    # ------------------------------------------------------------------
    async def _should_speak(self, stream_id: str) -> bool:
        """
        在真正发言之前，先以 Bot 人格「思考」此刻想不想说话。
        模拟真实人类的社交判断：不是每次轮到自己都要开口，
        而是先感受氛围、评估有没有值得说的、看心情状态，再决定。

        Returns:
            True = 想发言，False = 不想发言（跳过本轮）
        """
        persona = self._get_bot_persona()

        # 获取近期聊天记录
        context_limit = self.config.plugin.context_messages
        context_part = ""
        if context_limit > 0:
            recent = await self._get_recent_messages(stream_id, limit=context_limit)
            if recent:
                context_lines = []
                for msg in recent:
                    context_lines.append(f"{msg['sender']}: {msg['content']}")
                context_part = "\n".join(context_lines)
            else:
                context_part = "（暂无近期聊天记录）"

        # 当前时间信息（影响心情：深夜可能不想说话）
        from datetime import datetime as _dt
        now = _dt.now()
        hour = now.hour
        if 0 <= hour < 6:
            time_desc = "深夜（大家可能都睡了）"
        elif 6 <= hour < 9:
            time_desc = "清晨"
        elif 9 <= hour < 12:
            time_desc = "上午"
        elif 12 <= hour < 14:
            time_desc = "中午"
        elif 14 <= hour < 18:
            time_desc = "下午"
        elif 18 <= hour < 21:
            time_desc = "晚上"
        else:
            time_desc = "深夜"
        time_info = f"{now.strftime('%H:%M')}，{time_desc}"

        # 冷却状态：距离上次发言多久了
        last_time = self._last_chat_time.get(stream_id, 0)
        if last_time > 0:
            elapsed_min = (time.time() - last_time) / 60
            cooldown_status = f"距离上次发言约 {elapsed_min:.0f} 分钟"
        else:
            cooldown_status = "很久没在这个会话发言了"

        # 使用自定义模板或内置模板
        custom_template = self.config.plugin.thinking_prompt.strip()
        if custom_template:
            prompt = custom_template.format(
                persona=persona,
                context=context_part,
                time_info=time_info,
                cooldown_status=cooldown_status,
            )
        else:
            prompt = f"""你是{persona}。

现在是{time_info}。
{cooldown_status}。

当前群里的对话：
{context_part}

现在的问题是：此刻你想不想在这个群里说一句话？

请像一个真实人类一样思考：
- 大家聊的话题你有兴趣吗？你有想补充的吗？
- 你的性格让你此刻想插嘴吗？还是想安静看着？
- 这个时间段你精神吗？还是有点累/困了？
- 刚刚已经有人说了类似的话吗？你会不会显得多余？
- 有没有什么让你忍不住想吐槽或接梗的点？

请用第一人称"我"写出你此刻内心真实的想法，然后给出结论。
格式要求：先写一两句内心想法，最后单独一行输出结论，只能是"想"或"不想"。

示例：
（内心想法）... 
想"""

        result = await self._call_llm_api(
            prompt,
            temperature=self.config.plugin.thinking_temperature,
            max_tokens=self.config.plugin.thinking_max_tokens,
        )

        response = result.get("response", "").strip()
        if not result.get("success", False) or not response:
            # 内心独白失败时默认发言（保持原有行为）
            self.ctx.logger.debug("内心独白调用失败，默认发言")
            return True

        # 解析结论：最后一行是"想"或"不想"
        # 也兼容 "想发言" / "不想发言" / "想说话" / "不想说话" 等变体
        last_line = response.strip().split("\n")[-1].strip().rstrip("。").rstrip(".")
        self.ctx.logger.info(
            f"内心独白 (会话 {stream_id[:8]}...):\n{response}\n→ 结论行: '{last_line}'"
        )

        # 正面关键词
        positive = ["想", "想发言", "想说话", "想插嘴", "想接梗", "想吐槽", "想说"]
        # 负面关键词
        negative = ["不想", "不想发言", "不想说话", "不想插嘴", "算了", "还是不说", "保持沉默", "安静"]

        # 优先匹配完整短语
        for neg in negative:
            if neg in last_line:
                self.ctx.logger.info(f"内心独白结论：不想发言 — 匹配关键词 '{neg}'")
                return False
        for pos in positive:
            if pos in last_line:
                self.ctx.logger.info(f"内心独白结论：想发言 — 匹配关键词 '{pos}'")
                return True

        # 兜底：如果最后一行包含"不"字倾向于不想，否则想
        if "不" in last_line and "想" not in last_line:
            return False
        return True

    # ------------------------------------------------------------------
    # 核心：发起一次主动发言（带人格、上下文、重试和超时控制）
    # ------------------------------------------------------------------
    async def _initiate_chat(self, stream_id: str):
        """向指定会话发起一次主动发言"""
        # 0. 内心独白：先想想要不要说话
        if self.config.plugin.thinking_enabled:
            wants_to_speak = await self._should_speak(stream_id)
            if not wants_to_speak:
                self.ctx.logger.info(
                    f"内心独白决定不发言 (会话 {stream_id[:8]}...)，跳过本轮"
                )
                # 重置计时器，下次轮询时再"思考"
                self._last_chat_time[stream_id] = time.time()
                return

        # 1. 获取 Bot 人格
        persona = self._get_bot_persona()
        persona_part = f"你是{persona}。" if persona else ""

        # 2. 获取近期聊天记录
        context_part = ""
        context_limit = self.config.plugin.context_messages
        if context_limit > 0:
            recent = await self._get_recent_messages(stream_id, limit=context_limit)
            if recent:
                context_lines = ["近期聊天记录："]
                for msg in recent:
                    context_lines.append(f"{msg['sender']}: {msg['content']}")
                context_part = "\n".join(context_lines) + "\n"
            else:
                context_part = "（暂无近期聊天记录）\n"

        # 3. 构造 prompt
        prompt = f"""{persona_part}
{context_part}
请根据当前对话氛围，自然地发起一个新话题，或者延续大家正在聊的内容。
只说一句话，不要加任何解释或前缀。"""

        # 4. 重试调用 LLM（API 直连）
        model_id = self.config.plugin.model_id
        retries = self.config.plugin.retry_times
        retry_delay = self.config.plugin.retry_delay

        last_error = None
        for attempt in range(retries + 1):
            try:
                result = await self._call_llm_api(prompt)
                success = result.get("success", False)
                content = result.get("response", "").strip()

                if success and content:
                    await self.ctx.send.text(content, stream_id)
                    self.ctx.logger.info(
                        f"主动发言成功 (会话 {stream_id[:8]}..., 模型 {model_id}): {content}"
                    )
                    # 记录发言时间
                    self._last_chat_time[stream_id] = time.time()
                    return
                else:
                    error_msg = result.get("error") or "未知错误"
                    self.ctx.logger.error(
                        f"LLM生成失败 (尝试 {attempt+1}/{retries+1}, 模型 {model_id}): {error_msg}"
                    )
                    if attempt == retries:
                        break
                    await asyncio.sleep(retry_delay)
                    continue

            except Exception as e:
                last_error = e
                self.ctx.logger.warning(
                    f"LLM请求异常 (尝试 {attempt+1}/{retries+1}, 模型 {model_id}): {e}"
                )
                if attempt == retries:
                    break
                await asyncio.sleep(retry_delay)
                continue

        # 全部失败，发送 fallback
        fallback = "唔… 暂时想不到什么话题，大家聊吧~"
        self.ctx.logger.error(
            f"主动发言最终失败 (模型 {model_id}), 使用 fallback (最后错误: {last_error})"
        )
        await self.ctx.send.text(fallback, stream_id)
        self._last_chat_time[stream_id] = time.time()

    # ------------------------------------------------------------------
    # 辅助方法：解析白名单条目（支持群号和 stream_id）
    # ------------------------------------------------------------------
    async def _resolve_stream_id(self, entry: str) -> str:
        """
        将白名单条目解析为 stream_id。
        - 如果是纯数字（群号），通过 ctx.chat 查询对应的 stream_id
        - 如果不是数字（已经是 stream_id），直接返回
        - 查询结果会被缓存，避免重复调用
        """
        entry = entry.strip()
        if not entry:
            return ""

        # 纯数字 → 群号，需要查询 stream_id
        if entry.isdigit():
            # 先查缓存
            if entry in self._group_to_stream_cache:
                return self._group_to_stream_cache[entry]

            # 通过 SDK 查询
            try:
                streams = await self.ctx.chat.get_all_streams()
                if isinstance(streams, list):
                    for s in streams:
                        if isinstance(s, dict) and str(s.get("group_id", "")) == entry:
                            stream_id = str(s.get("session_id") or "")
                            if stream_id:
                                self._group_to_stream_cache[entry] = stream_id
                                self.ctx.logger.info(f"群号 {entry} → stream_id {stream_id[:8]}...")
                                return stream_id
            except Exception as e:
                self.ctx.logger.debug(f"通过群号查询 stream_id 失败 ({entry}): {e}")

            self.ctx.logger.warning(f"群号 {entry} 无法查到对应的 stream_id，请确认群号正确")
            return ""

        # 非数字 → 已经是 stream_id
        return entry

    # ------------------------------------------------------------------
    # 辅助方法：获取目标会话列表
    # ------------------------------------------------------------------
    async def _get_whitelisted_streams(self) -> List[str]:
        """
        获取白名单中的会话列表。
        如果白名单为空，则不生效（返回空列表）；
        如果白名单不为空，则仅返回白名单中且存在于当前会话里的会话。
        支持直接填写群号（纯数字），会自动查询对应的 stream_id。
        """
        # 白名单为空 → 不生效
        whitelist = self.config.plugin.whitelist
        if not whitelist:
            return []

        # 通过 SDK 获取所有会话
        try:
            all_streams = await self.ctx.chat.get_all_streams()
        except Exception as e:
            self.ctx.logger.error(f"获取会话列表失败: {e}")
            return []

        if not all_streams:
            return []

        # 提取所有有效的 stream_id
        valid_stream_ids = set()
        for s in all_streams:
            if isinstance(s, dict):
                sid = s.get("session_id", "")
                if sid:
                    valid_stream_ids.add(str(sid))

        # 解析白名单条目（群号 → stream_id）
        resolved_ids = []
        for entry in whitelist:
            stream_id = await self._resolve_stream_id(entry)
            if stream_id:
                resolved_ids.append(stream_id)

        # 只返回白名单中存在的会话
        valid_set = set(resolved_ids)
        return [s for s in valid_stream_ids if s in valid_set]

    # ------------------------------------------------------------------
    # 定时发言调度器
    # ------------------------------------------------------------------
    async def _schedule_chat(self):
        """主循环：按每个会话的独立间隔检查并发言"""
        self._shutdown_event = asyncio.Event()
        poll_sec = self.config.plugin.poll_interval

        while not self._shutdown_event.is_set():
            if not self.config.plugin.enabled:
                await asyncio.sleep(min(60, poll_sec))
                continue

            target_streams = await self._get_whitelisted_streams()

            if not target_streams:
                self.ctx.logger.info("未找到任何目标会话，等待后续扫描...")
                await asyncio.sleep(poll_sec)
                continue

            now = time.time()

            for stream_id in target_streams:
                if self._shutdown_event.is_set():
                    break

                # 获取该会话的独立配置
                sess_cfg = self._get_session_config(stream_id)
                if not sess_cfg.enabled:
                    continue

                # 检查是否到了发言时间
                last_time = self._last_chat_time.get(stream_id, 0)
                interval_sec = sess_cfg.interval_minutes * 60
                elapsed = now - last_time

                if elapsed < interval_sec:
                    continue

                # 概率判定
                if random.random() < sess_cfg.probability:
                    await self._initiate_chat(stream_id)
                    await asyncio.sleep(self.config.plugin.send_cooldown)
                else:
                    # 即使本次不发言，也重置计时器（下次到时再判定）
                    self._last_chat_time[stream_id] = now

            await asyncio.sleep(poll_sec)

    # ------------------------------------------------------------------
    # 生命周期
    # ------------------------------------------------------------------
    async def on_load(self) -> None:
        self.ctx.logger.info(
            "主动发言插件 v2 已加载（API 直连 + 白名单 + 独立间隔 + 人格继承 + 内心独白）"
        )
        self._scheduler_task = asyncio.create_task(self._schedule_chat())

    async def on_unload(self) -> None:
        self.ctx.logger.info("主动发言插件 v2 正在卸载...")
        if self._shutdown_event:
            self._shutdown_event.set()
        if self._scheduler_task:
            self._scheduler_task.cancel()
            try:
                await self._scheduler_task
            except asyncio.CancelledError:
                pass
        self.ctx.logger.info("主动发言插件 v2 已卸载")

    async def on_config_update(self, new_config: dict) -> None:
        self.ctx.logger.debug(f"配置已更新: {new_config}")
        # 配置更新后，无需重启调度器，下一轮循环会自动读取新配置

    # ------------------------------------------------------------------
    # 手动命令
    # ------------------------------------------------------------------
    @Command("主动发言", description="手动触发一次主动发言（在当前会话中）", pattern=r"^/chat$")
    async def manual_chat(self, stream_id: str = "", **kwargs: Any) -> tuple[bool, str, int]:
        """手动发言命令：在当前会话中触发一次主动发言"""
        if not stream_id:
            streams = await self._get_whitelisted_streams()
            if streams:
                stream_id = streams[0]
                self.ctx.logger.warning("手动命令未获取到当前会话，使用第一个目标会话")
            else:
                return False, "没有可用的会话，无法发言", 2

        await self._initiate_chat(stream_id)
        return True, "触发主动发言", 2

    @Command("会话ID", description="查看当前会话的 stream_id（用于配置白名单）", pattern=r"^/talk_id$")
    async def show_stream_id(self, stream_id: str = "", **kwargs: Any) -> tuple[bool, str, int]:
        """显示当前会话的 stream_id，方便用户配置白名单"""
        if not stream_id:
            return False, "无法获取当前会话 ID，请确保在群聊或私聊中使用此命令", 2

        # 尝试通过 ctx.chat 获取群号
        group_id = ""
        try:
            streams = await self.ctx.chat.get_all_streams()
            if isinstance(streams, list):
                for s in streams:
                    if isinstance(s, dict) and s.get("session_id") == stream_id:
                        group_id = str(s.get("group_id") or "")
                        break
        except Exception:
            pass

        lines = [
            "📋 当前会话信息：",
            f"stream_id: {stream_id}",
        ]
        if group_id:
            lines.append(f"群号: {group_id}")
        lines.append("")
        lines.append("💡 将 stream_id 或群号填入 whitelist 即可启用自动发言")

        return True, "\n".join(lines), 2

    @Command("会话列表", description="列出所有可用的 stream_id", pattern=r"^/talk_list$")
    async def list_streams(self, **kwargs: Any) -> tuple[bool, str, int]:
        """列出所有可用的 stream_id"""
        try:
            streams = await self.ctx.chat.get_all_streams()
        except Exception as e:
            return False, f"❌ 获取会话列表失败: {e}", 2

        if not streams:
            return True, "📭 暂无任何会话记录\n💡 在群里发消息让麦麦回复后，会话会自动创建", 2

        lines = [f"📋 共 {len(streams)} 个会话：", ""]
        for i, s in enumerate(streams, 1):
            if isinstance(s, dict):
                sid = s.get("session_id", "")
                gid = s.get("group_id", "")
                if sid:
                    if gid:
                        lines.append(f"{i}. {sid} (群号: {gid})")
                    else:
                        lines.append(f"{i}. {sid}")

        lines.append("")
        lines.append("💡 将 stream_id 或群号填入 whitelist 即可启用自动发言")
        return True, "\n".join(lines), 2

    @Command("测试发言", description="测试 LLM API 连接和发言功能", pattern=r"^/talk_test$")
    async def test_chat(self, stream_id: str = "", **kwargs: Any) -> tuple[bool, str, int]:
        """测试 LLM API 连接是否正常，以及发言功能是否可用"""
        if not stream_id:
            return False, "❌ 无法获取当前会话 ID，请确保在群聊或私聊中使用此命令", 2

        # 测试 1: API 连接
        test_prompt = "你好，这是一条测试消息。请回复'连接成功'。"
        result = await self._call_llm_api(test_prompt, max_tokens=50)

        if not result.get("success", False):
            error = result.get("error", "未知错误")
            return False, f"❌ LLM API 连接失败：{error}", 2

        llm_response = result.get("response", "").strip()

        # 测试 2: 发送消息
        try:
            send_ok = await self.ctx.send.text(
                f"🧪 测试消息\nLLM 回复：{llm_response}",
                stream_id
            )
            if not send_ok:
                return False, "❌ 消息发送失败，请检查平台连接", 2
        except Exception as e:
            return False, f"❌ 消息发送异常: {e}", 2

        return True, f"✅ 测试通过！\nLLM 回复：{llm_response}", 2


# ======================================================================
# 入口
# ======================================================================

def create_plugin():
    return InitiativeTalkPlugin()
