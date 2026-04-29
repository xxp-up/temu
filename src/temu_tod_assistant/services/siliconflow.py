from __future__ import annotations

import base64
import json
from dataclasses import dataclass

import httpx


@dataclass(slots=True)
class SiliconFlowModel:
    id: str
    owned_by: str = ""


@dataclass(slots=True)
class SiliconFlowTestResult:
    text_ok: bool
    text_message: str
    vision_ok: bool
    vision_message: str


class SiliconFlowError(RuntimeError):
    """Raised when SiliconFlow model operations fail."""


class SiliconFlowModelService:
    DEFAULT_TEXT_MODEL = "Qwen/Qwen2.5-7B-Instruct"
    DEFAULT_VISION_MODEL = "Qwen/Qwen3-VL-32B-Instruct"
    _TEST_IMAGE_BASE64 = (
        "iVBORw0KGgoAAAANSUhEUgAAACAAAAAgCAIAAAD8GO2jAAAAN0lEQVR4nO3RwQ0AMAjDwJT9d05HMB9+vgGCZF7bXJrT9XhgwR8gEyETIRMhEyETIRMhEyEThXzH8QM9OMM6fAAAAABJRU5ErkJggg=="
    )

    def list_models(self, *, base_url: str, api_key: str, timeout_seconds: int = 30) -> list[SiliconFlowModel]:
        endpoint = f"{base_url.rstrip('/')}/models"
        headers = self._build_headers(api_key)
        try:
            with httpx.Client(timeout=timeout_seconds) as client:
                response = client.get(endpoint, headers=headers)
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise SiliconFlowError(self._extract_http_error_message(exc.response)) from exc
        except httpx.HTTPError as exc:
            raise SiliconFlowError(f"模型列表拉取失败：{exc}") from exc
        payload = response.json()
        data = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(data, list):
            raise SiliconFlowError("模型列表返回格式无法识别。")
        models = [
            SiliconFlowModel(
                id=str(item.get("id") or "").strip(),
                owned_by=str(item.get("owned_by") or "").strip(),
            )
            for item in data
            if isinstance(item, dict) and str(item.get("id") or "").strip()
        ]
        if not models:
            raise SiliconFlowError("当前账号未返回任何可用模型。")
        models.sort(key=lambda item: item.id.lower())
        return models

    def test_models(
        self,
        *,
        base_url: str,
        api_key: str,
        text_model: str,
        vision_model: str,
        request_timeout_seconds: int,
        vision_timeout_seconds: int,
    ) -> SiliconFlowTestResult:
        text_ok = False
        text_message = "未测试"
        vision_ok = False
        vision_message = "未测试"

        try:
            self._test_text_completion(
                base_url=base_url,
                api_key=api_key,
                model=text_model,
                timeout_seconds=request_timeout_seconds,
            )
            text_ok = True
            text_message = "文本模型连接正常。"
        except SiliconFlowError as exc:
            text_message = str(exc)

        try:
            self._test_vision_completion(
                base_url=base_url,
                api_key=api_key,
                model=vision_model,
                timeout_seconds=vision_timeout_seconds,
            )
            vision_ok = True
            vision_message = "视觉模型连接正常。"
        except SiliconFlowError as exc:
            vision_message = str(exc)

        return SiliconFlowTestResult(
            text_ok=text_ok,
            text_message=text_message,
            vision_ok=vision_ok,
            vision_message=vision_message,
        )

    def _test_text_completion(self, *, base_url: str, api_key: str, model: str, timeout_seconds: int) -> None:
        if not model.strip():
            raise SiliconFlowError("请先填写文本模型。")
        payload = {
            "model": model.strip(),
            "temperature": 0,
            "max_tokens": 8,
            "messages": [{"role": "user", "content": "Return OK"}],
        }
        self._post_chat_completions(base_url, api_key, payload, timeout_seconds, "文本模型测试失败")

    def _test_vision_completion(self, *, base_url: str, api_key: str, model: str, timeout_seconds: int) -> None:
        if not model.strip():
            raise SiliconFlowError("请先填写视觉模型。")
        payload = {
            "model": model.strip(),
            "temperature": 0,
            "max_tokens": 16,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "Describe this image in one short phrase."},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/png;base64,{self._TEST_IMAGE_BASE64}"},
                        },
                    ],
                }
            ],
        }
        self._post_chat_completions(base_url, api_key, payload, timeout_seconds, "视觉模型测试失败")

    def _post_chat_completions(
        self,
        base_url: str,
        api_key: str,
        payload: dict[str, object],
        timeout_seconds: int,
        label: str,
    ) -> None:
        endpoint = f"{base_url.rstrip('/')}/chat/completions"
        headers = self._build_headers(api_key)
        try:
            with httpx.Client(timeout=timeout_seconds) as client:
                response = client.post(endpoint, headers=headers, json=payload)
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise SiliconFlowError(f"{label}：{self._extract_http_error_message(exc.response)}") from exc
        except httpx.HTTPError as exc:
            raise SiliconFlowError(f"{label}：{exc}") from exc
        data = response.json()
        try:
            data["choices"][0]["message"]
        except (KeyError, IndexError, TypeError) as exc:
            raise SiliconFlowError(f"{label}：返回格式无法识别。") from exc

    def _build_headers(self, api_key: str) -> dict[str, str]:
        token = api_key.strip()
        if not token:
            raise SiliconFlowError("请先填写 AI API Key。")
        return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    def _extract_http_error_message(self, response: httpx.Response) -> str:
        if response.status_code == 401:
            return "状态码 401：当前 API Key 无效、已失效，或与当前 API 域名不匹配。若 key 来自 cloud.siliconflow.cn，请优先使用 https://api.siliconflow.cn/v1 。"
        try:
            payload = response.json()
        except (ValueError, json.JSONDecodeError):
            payload = {}
        if isinstance(payload, dict):
            error = payload.get("error")
            if isinstance(error, dict) and error.get("message"):
                return str(error["message"])
            if isinstance(error, str) and error:
                return error
            message = payload.get("message")
            if isinstance(message, str) and message:
                return message
        return f"状态码 {response.status_code}"
