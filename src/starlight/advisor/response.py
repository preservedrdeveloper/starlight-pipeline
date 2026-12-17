"""Domain validation always runs, regardless of the selected LLM adapter."""

from ..llm import LLMError, LLMProvider


def validated_json(report, provider: LLMProvider, prompt, validator):
    data = provider.generate_json(system_prompt=prompt, report=report)
    try:
        return validator(data, report)
    except (KeyError, TypeError, ValueError, IndexError, RecursionError):
        raise LLMError("AI 返回的建议未通过校验，已保留本地报告。") from None
