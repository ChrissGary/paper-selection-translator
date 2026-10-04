"""论文阅读的纯文本处理；不访问网络或用户数据目录。"""
from __future__ import annotations

import re


def normalize_pdf_text(text: str) -> str:
    """合并普通段落内的单换行，保留空行和可识别的列表、公式及代码。

    普通连字符可能是复合词的一部分，因此不猜测删除；只有排版软连字符
    才可以安全移除。该功能由用户开启，不能恢复 PDF 已丢失的版面结构。
    """
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.translate(str.maketrans({"ﬁ": "fi", "ﬂ": "fl"}))
    lines = text.split("\n")
    output: list[str] = []
    previous_plain = False
    in_code = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith(("```", "~~~")):
            in_code = not in_code
            output.append(line)
            previous_plain = False
            continue
        structured = (
            in_code
            or line.startswith(("    ", "\t"))
            or "\t" in line
            or bool(re.match(r"^(?:[-*•#>]\s|\d+[.)]\s|\[\d+\]|\\|\$)", stripped))
            or bool(re.search(r"[=∑∫≤≥]|\s{3,}", stripped))
        )
        if not stripped:
            output.append("")
            previous_plain = False
        elif structured:
            output.append(line)
            previous_plain = False
        else:
            if previous_plain:
                # 软连字符是排版断词标志；普通 '-' 则保留。
                if output[-1].endswith("\u00ad"):
                    output[-1] = output[-1][:-1] + stripped
                elif output[-1].endswith("-"):
                    output[-1] += stripped
                else:
                    output[-1] += " " + stripped
            else:
                output.append(stripped)
            previous_plain = True
    return "\n".join(output).replace("\u00ad", "").strip()


def prepare_source(text: str, *, cleanup: bool, max_chars: int) -> str:
    """先整理再检查上限；拒绝过长输入，不静默丢掉原文末尾。"""
    result = normalize_pdf_text(text) if cleanup else text.strip()
    if len(result) > max_chars:
        raise ValueError(f"原文共 {len(result)} 字，超过 {max_chars} 字上限，请分段选择。")
    return result


def filter_history(items: list[dict], query: str = "") -> list[dict]:
    """新记录优先；多个关键词同时匹配原文、译文或模型名称。"""
    words = query.casefold().split()
    return [
        item for item in reversed(items[-100:])
        if all(word in " ".join(str(item.get(key, "")) for key in
                               ("source", "translation", "model")).casefold()
               for word in words)
    ]


def bilingual_text(source: str, translation: str) -> str:
    return f"原文：\n{source}\n\n译文与解析：\n{translation}"
