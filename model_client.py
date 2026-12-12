"""OpenAI-compatible chat client for BUPT 人人有算力."""
import json
import os
import re
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

DEFAULT_URL = "https://myai.bupt.edu.cn/llm-gw/v1"
PROVIDER = "bupt-my-ai"
DEFAULT_MODEL = "deepseek-v4-flash"
QWEN_MODEL_NAMES = ("qwen3827b",)
CHAT_MODELS = (
    ("deepseekv4flash", "deepseekv41flash"),
    QWEN_MODEL_NAMES,
)

class ModelError(RuntimeError):
    pass

class FreeQuotaError(ModelError):
    pass

class AccountBillingError(ModelError):
    pass

class AuthenticationError(ModelError):
    pass

def user_setting(name):
    if os.name != "nt":
        return ""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as settings:
            value, _ = winreg.QueryValueEx(settings, name)
    except OSError:
        return ""
    return value.strip() if isinstance(value, str) else ""

def bupt_api_key():
    for name in ("BUPT_API_KEY", "OPENAI_API_KEY", "DASHSCOPE_API_KEY"):
        for value in (os.environ.get(name, ""), user_setting(name)):
            key = value.strip()
            if key and (name == "BUPT_API_KEY" or key.startswith("sk-bupt-")):
                return key
    raise AuthenticationError("未读到北邮 API Key。请配置 BUPT_API_KEY，再打开应用。")

def model_name(value):
    return re.sub(r"[^a-z0-9]", "", value.rsplit("/", 1)[-1].lower())

def choose_chat_model(rows):
    for aliases in CHAT_MODELS:
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get("id"), str):
                continue
            fields = (row.get("id"), row.get("name"), row.get("display_name"))
            if any(isinstance(value, str) and model_name(value) in aliases for value in fields):
                return row["id"]
    raise ModelError("北邮模型列表中未识别到 DeepSeek V4 Flash 或 Qwen3.8 27B。请用 BUPT_MODEL 设置控制台里的对话模型 ID。")

def parse_model_json(content):
    if not isinstance(content, str):
        raise ValueError("model content must be text")
    content = re.sub(r"^\s*<think>.*?</think>\s*", "", content, count=1, flags=re.S).strip()
    fenced = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", content, flags=re.I | re.S)
    return json.loads(fenced.group(1) if fenced else content)

class ModelClient:
    provider = PROVIDER

    def __init__(self):
        self.url = DEFAULT_URL
        self.key = bupt_api_key()
        self._model = (os.environ.get("BUPT_MODEL", "").strip() or user_setting("BUPT_MODEL"))
        if self._model and re.search(r"bge|embedding|rerank", self._model, re.I):
            raise ModelError("BUPT_MODEL 请填对话模型 ID。向量和重排模型无法用于聊天。")
        self._opener = None

    @property
    def model(self):
        if not self._model:
            try:
                reply = self._request("/models", timeout=12)
            except HTTPError as exc:
                if exc.code not in (403, 404, 405):
                    self._raise_service_error(exc, operation="模型列表接口")
                # Some compatible gateways expose chat but omit the model registry.
                self._model = DEFAULT_MODEL
            else:
                rows = reply.get("data")
                if not isinstance(rows, list):
                    raise ModelError("北邮模型列表格式无法识别。请用 BUPT_MODEL 填写对话模型 ID。")
                self._model = choose_chat_model(rows)
        return self._model

    def _request(self, path, *, body=None, timeout=90):
        request = Request(self.url + path,
                          data=json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None,
                          headers={"Content-Type": "application/json"},
                          method="POST" if body is not None else "GET")
        request.add_unredirected_header("Authorization", "Bearer " + self.key)
        try:
            # The Windows system proxy interrupted TLS to this school gateway.
            if self._opener is None:
                self._opener = build_opener(ProxyHandler({}))
            with self._opener.open(request, timeout=timeout) as response:
                result = json.load(response)
        except HTTPError:
            raise
        except OSError as exc:
            if isinstance(getattr(exc, "reason", exc), TimeoutError):
                raise ModelError("等待北邮网关回复超时，可以稍后再试。") from None
            raise ModelError("连接北邮网关失败。") from None
        except ValueError:
            raise ModelError("北邮网关返回了无法识别的内容。") from None
        if not isinstance(result, dict):
            raise ModelError("北邮网关返回了无法识别的内容。")
        return result

    def _raise_service_error(self, exc, *, operation):
        try:
            error = json.load(exc).get("error", {})
            code = error.get("code") or error.get("type")
        except (ValueError, AttributeError):
            code = None
        if exc.code == 401:
            raise AuthenticationError("北邮 API Key 未通过认证，请检查本机保存的北邮密钥。") from None
        if code in ("insufficient_quota", "quota_exceeded", "insufficient_balance"):
            raise FreeQuotaError("北邮模型额度不足，本次已停止。") from None
        if exc.code == 402:
            raise AccountBillingError("北邮网关报告余额不足，本次已停止。") from None
        if exc.code == 404 or code == "model_not_found":
            raise ModelError("北邮网关未找到所选模型。请核对 BUPT_MODEL 是否填写了实际对话模型 ID。") from None
        if exc.code == 429:
            raise ModelError(f"北邮{operation}返回 HTTP 429，服务暂时限制请求。") from None
        raise ModelError(f"北邮{operation}返回 HTTP {exc.code}。") from None

    def chat(self, system, prompt, *, json_mode=True, max_tokens=2400, schema=None,
             disable_thinking=False):
        if schema is not None:
            system += "\n仅返回符合以下 JSON Schema 的 JSON 对象，不加 Markdown 围栏或说明。\n"
            system += json.dumps(schema, ensure_ascii=False, separators=(",", ":"))
        elif json_mode:
            system += "\n仅返回 JSON 对象，不加 Markdown 围栏或说明。"
        model = self.model
        body = {"model": model, "temperature": 0, "max_tokens": max_tokens,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}]}
        if disable_thinking and model_name(model) in QWEN_MODEL_NAMES:
            body["chat_template_kwargs"] = {"enable_thinking": False}
        try:
            payload = self._request("/chat/completions", body=body)
        except HTTPError as exc:
            self._raise_service_error(exc, operation="对话接口")
        try:
            first = payload["choices"][0]
            if first.get("finish_reason") == "length":
                raise ModelError("北邮模型输出达到长度上限，答复被截断。可以把问题缩到一项再问。")
            content = first["message"]["content"]
        except (AttributeError, KeyError, IndexError, TypeError):
            raise ModelError("北邮对话接口的响应缺少可读取的回复字段。") from None
        if not isinstance(content, str) or not content.strip():
            raise ModelError("北邮对话接口返回了空白或非文本答复。")
        try:
            result = parse_model_json(content) if json_mode or schema is not None else content
        except ValueError:
            raise ModelError("北邮模型返回了文本，但格式不符合程序要求的 JSON。") from None
        return result, {"provider": self.provider, "model": payload.get("model") or model,
                        "usage": payload.get("usage"), "calls": 1}

