"""Optional single-request JSON interpretation. No file, command or tool access."""

import json
from http.client import HTTPException, HTTPSConnection

from .tuning import validate_changes

MODEL = "deepseek-flash"
PROMPT = """你是拾星的观测分析助手。只根据本次 json 数据，用简明中文说明最值得核查的现象和一次对照实验。
统计针对配准成功的可用帧。FWHM 和 RMS 单位为像素，背景为三通道中位数的均值。
end_vs_start_pct 比较有数据的最后四分之一和最前四分之一的中位数。
order 为 input 时拍摄时间未知，禁止假定先后变化。indices 是原文件序号，start/end 是排序后的序位。
薄云、失焦或跟踪问题只能作为待核实的假设。没有证据时说明不足。禁止编造数值或观测条件。
selection_previews 只是输入帧统计，尚未实验，不可承诺信噪比或成片改善。
你的任务是辅助用户调节本地堆叠参数。你没有图片或工具。仅提议一次有明确依据的参数对照，不得声称看过图像或已完成合成。
结合 objective 和 configuration，优先一次只改一项，必要时组合。faint_nebula 优先保留曝光，sharp_stars 优先星点形状。
changes 仅包含要修改的参数，键和值必须取自 capabilities，保持原样返回空对象。筛选阈值 0 表示不限，sigma 为 0 表示关闭。
method 是帧权重，sigma 和 iterations 是跨帧异常像素剔除阈值和迭代上限，至少需要五帧。不能从星点形状推断最佳 sigma。
summary 说明证据、为什么改这些参数及潜在代价，check 说明堆叠后应如何验证。手动排除帧、参考帧设置和分块大小不可修改。
只输出 json，格式示例 {"summary":"依据和代价","check":"对比实验","changes":{},"evidence":["fwhm"]}。
evidence 必须引用一至三个 statistics 的指标名，summary 和 check 各不超过 240 字。"""


class AdvisorError(Exception):
    """Public message must not contain upstream data or credentials."""


def validate(data, report):
    if not isinstance(data, dict) or set(data) != {
        "summary",
        "check",
        "evidence",
        "changes",
    }:
        raise ValueError
    for key in ("summary", "check"):
        if not isinstance(data[key], str) or not 1 <= len(data[key].strip()) <= 240:
            raise ValueError
    evidence = data["evidence"]
    if (
        not isinstance(evidence, list)
        or not 1 <= len(evidence) <= 3
        or not all(
            isinstance(key, str) and report["statistics"].get(key, {}).get("n")
            for key in evidence
        )
    ):
        raise ValueError
    validate_changes(data["changes"], report)
    if set(data["changes"]) == {"keep"} and not any(
        t["keep"] == data["changes"]["keep"] and t["accepted"] >= 2
        for t in report["selection_previews"]
    ):
        raise ValueError
    return data


def request_json(report, key, prompt, validator):
    payload = dict(
        model=MODEL,
        thinking={"type": "disabled"},
        max_tokens=800,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": prompt},
            {
                "role": "user",
                "content": json.dumps(report, allow_nan=False, separators=(",", ":")),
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
                "Authorization": "Bearer " + key,
                "Content-Type": "application/json",
            },
        )
        response = connection.getresponse()
        if response.status != 200:
            raise AdvisorError(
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
        return validator(json.loads(message["content"]), report)
    except (OSError, HTTPException):
        raise AdvisorError("DeepSeek 连接失败或超时，本地报告仍可用。") from None
    except (KeyError, TypeError, ValueError, IndexError, RecursionError):
        raise AdvisorError("DeepSeek 返回的建议未通过校验，已保留本地报告。") from None
    finally:
        connection.close()


def interpret(report, key):
    return request_json(report, key, PROMPT, validate)
