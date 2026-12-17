"""DeepSeek transport only. No task-specific prompts or validators."""

import json
from http.client import HTTPException, HTTPSConnection

from . import LLMError

MODEL = "deepseek-flash"


class DeepSeekProvider:
    def __init__(self, key: str):
        self._key = key

    def generate_json(self, *, system_prompt, report):
        payload = dict(
            model=MODEL,
            thinking={"type": "disabled"},
            max_tokens=800,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": system_prompt},
                {
                    "role": "user",
                    "content": json.dumps(
                        report, allow_nan=False, separators=(",", ":")
                    ),
                },
            ],
        )
        connection = HTTPSConnection("api.deepseek.com", timeout=25)
        try:
            connection.request(
                "POST",
                "/chat/completions",
                json.dumps(payload).encode(),
                headers={
                    "Authorization": "Bearer " + self._key,
                    "Content-Type": "application/json",
                },
            )
            response = connection.getresponse()
            if response.status != 200:
                raise LLMError(
                    f"DeepSeek 请求失败（HTTP {response.status}），本地报告仍可用。"
                )
            body = response.read(65537)
            if len(body) > 65536:
                raise ValueError
            choice = json.loads(body)["choices"][0]
            message = choice["message"]
            if (
                choice["finish_reason"] != "stop"
                or not isinstance(message, dict)
                or message.get("tool_calls")
                or message.get("function_call")
            ):
                raise ValueError
            return json.loads(message["content"])
        except (OSError, HTTPException):
            raise LLMError("DeepSeek 连接失败或超时，本地报告仍可用。") from None
        except (KeyError, TypeError, ValueError, IndexError, RecursionError):
            raise LLMError("DeepSeek 返回的建议未通过校验，已保留本地报告。") from None
        finally:
            connection.close()
