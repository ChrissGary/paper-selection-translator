"""用固定自拟样本比较本机模型；不读取历史、不调用在线翻译、不自动换模型。"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import statistics
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import requests
from src.translator import AcademicTranslator, OllamaTranslator
from src.term_extraction import extract_terms


# 在运行前固定样例；记录完整输出，不能把“返回成功”称为“翻译准确率”。
CASES = [
    ("translation", "negation", "No significant difference was observed between the two groups; however, a small benefit cannot be excluded."),
    ("translation", "association", "Higher biomarker levels were associated with mortality, but this observational study does not establish causality."),
    ("translation", "numbers", "The signal was sampled at 250 Hz for 12 s; the threshold was 0.05 mV, not 0.5 mV."),
    ("translation", "methods", "Blind source separation recovered three components from the noisy signal without using the ground-truth frequency curves."),
    ("analysis", "qualification", "Although the model improved sensitivity in the validation cohort, its specificity remained unchanged, suggesting that external validation is still required."),
    ("analysis", "uncertainty", "The association, which persisted after adjustment for age and sex, should be interpreted cautiously because residual confounding cannot be excluded."),
    ("terms", "terminology", "Blind source separation improves signal decomposition, but residual confounding and the confidence interval require careful interpretation."),
]


def run_case(model, mode, source):
    if mode == "translation":
        return OllamaTranslator(model).translate(source, "zh-CN").text
    if mode == "analysis":
        # 直接调用本地分析，失败记为失败，不能让在线回退掩盖模型问题。
        return AcademicTranslator(model)._deep_analyze(source, "zh-CN").text
    rows, status = extract_terms(source, model)
    if status != "本地模型识别，收藏前请核对":
        raise RuntimeError(status)
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", nargs="+", required=True)
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    session = requests.Session()
    session.trust_env = False
    tags_response = session.get("http://127.0.0.1:11434/api/tags", timeout=5)
    tags_response.raise_for_status()
    tags = tags_response.json()["models"]
    installed = {entry["name"]: entry for entry in tags}
    missing = [model for model in args.models if model not in installed]
    if missing:
        parser.error("Models not installed: " + ", ".join(missing))
    version = session.get("http://127.0.0.1:11434/api/version", timeout=5).json()
    report = {"created_utc": datetime.now(timezone.utc).isoformat(), "ollama": version,
              "repeats": args.repeats, "models": [],
              "limitation": "Synthetic smoke comparison, not a blinded translation benchmark."}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    for model in args.models:
        entry = {"model": model, "digest": installed[model]["digest"], "runs": []}
        report["models"].append(entry)
        started = time.perf_counter()
        warmup = OllamaTranslator(model).translate("The signal is stable.", "zh-CN").text
        entry["warmup"] = {"seconds": round(time.perf_counter() - started, 3), "output": warmup}
        for repeat in range(args.repeats):
            for mode, name, source in CASES:
                row = {"repeat": repeat + 1, "mode": mode, "case": name, "source": source}
                started = time.perf_counter()
                try:
                    row["output"] = run_case(model, mode, source)
                    row["ok"] = True
                except Exception as exc:
                    row["ok"] = False
                    row["error"] = str(exc)
                row["seconds"] = round(time.perf_counter() - started, 3)
                entry["runs"].append(row)
                print(f"{model} {mode}/{name} {row['seconds']}s ok={row['ok']}", flush=True)
                # 每题保存，模型异常或中断时也保留已经完成的证据。
                args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        entry["median_seconds"] = {
            mode: round(statistics.median(row["seconds"] for row in entry["runs"]
                        if row["mode"] == mode), 3)
            for mode in ("translation", "analysis", "terms")
        }
        # 只卸载刚测的模型，避免两个权重同时驻留挤占显存；不删除模型文件。
        session.post("http://127.0.0.1:11434/api/generate",
                     json={"model": model, "keep_alive": 0}, timeout=30).raise_for_status()
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
