"""意图路由评测：跑 eval/questions.json，输出混淆矩阵与误拦 / 漏拦率。

用法：
    .\\.venv\\Scripts\\python.exe eval\\run_eval.py
    .\\.venv\\Scripts\\python.exe eval\\run_eval.py --limit 20
    .\\.venv\\Scripts\\python.exe eval\\run_eval.py --output eval/result.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from app.services.intent import ROUTES, check_intent  # noqa: E402

DEFAULT_QUESTIONS = ROOT / "eval" / "questions.json"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="DataPilot 意图路由评测")
    parser.add_argument("--questions", type=Path, default=DEFAULT_QUESTIONS)
    parser.add_argument("--limit", type=int, default=0, help="只跑前 N 条，0 表示全部")
    parser.add_argument("--output", type=Path, default=None, help="把汇总和明细写成 JSON")
    parser.add_argument("--sleep", type=float, default=0.0, help="每条之间的间隔秒数")
    return parser.parse_args()


async def run_cases(cases: list[dict], sleep: float) -> list[dict]:
    results = []
    for index, case in enumerate(cases, 1):
        pred = await check_intent(case["question"])
        results.append(
            {
                "question": case["question"],
                "gold": case["route"],
                "pred": pred["route"],
                "confidence": pred["confidence"],
                "reason": pred["reason"],
            }
        )
        mark = "✓" if pred["route"] == case["route"] else "✗"
        print(f"[{index}/{len(cases)}] {mark} gold={case['route']:<9} pred={pred['route']:<9} {case['question']}")
        if sleep:
            await asyncio.sleep(sleep)
    return results


def summarize(results: list[dict]) -> dict:
    labels = sorted(ROUTES)
    matrix = {gold: {pred: 0 for pred in labels} for gold in labels}
    for row in results:
        if row["gold"] in labels and row["pred"] in labels:
            matrix[row["gold"]][row["pred"]] += 1

    per_class = {}
    for label in labels:
        total = sum(matrix[label].values())
        correct = matrix[label][label]
        per_class[label] = {
            "total": total,
            "correct": correct,
            "recall": correct / total if total else 0.0,
        }

    total = len(results)
    correct = sum(1 for row in results if row["gold"] == row["pred"])
    data_total = sum(1 for row in results if row["gold"] == "data")
    data_rejected = sum(1 for row in results if row["gold"] == "data" and row["pred"] != "data")
    non_data_total = total - data_total
    non_data_leaked = sum(1 for row in results if row["gold"] != "data" and row["pred"] == "data")

    return {
        "total": total,
        "accuracy": correct / total if total else 0.0,
        "false_reject_rate": data_rejected / data_total if data_total else 0.0,
        "leak_rate": non_data_leaked / non_data_total if non_data_total else 0.0,
        "per_class": per_class,
        "matrix": matrix,
        "labels": labels,
        "results": results,
    }


def print_report(summary: dict) -> None:
    print("\n=== 汇总 ===")
    print(f"样本数: {summary['total']}  准确率: {summary['accuracy']:.1%}")
    print(f"误拦率（data → 非 data）: {summary['false_reject_rate']:.1%}")
    print(f"漏拦率（非 data → data）: {summary['leak_rate']:.1%}")

    print("\n每类召回：")
    for label, stat in summary["per_class"].items():
        print(f"  {label:<9} {stat['correct']}/{stat['total']} = {stat['recall']:.1%}")

    print("\n混淆矩阵（行=真实，列=预测）：")
    labels = summary["labels"]
    print(" " * 10 + "".join(f"{label:>10}" for label in labels))
    for gold in labels:
        cells = "".join(f"{summary['matrix'][gold][pred]:>10}" for pred in labels)
        print(f"{gold:<10}{cells}")

    errors = [row for row in summary["results"] if row["gold"] != row["pred"]]
    if errors:
        print("\n错误样本：")
        for row in errors:
            print(f"  真实={row['gold']:<9} 预测={row['pred']:<9} {row['question']}")


async def main() -> None:
    args = parse_args()
    cases = json.loads(args.questions.read_text(encoding="utf-8"))
    if args.limit:
        cases = cases[: args.limit]

    print(f"加载 {len(cases)} 条，开始评测…\n")
    results = await run_cases(cases, args.sleep)
    summary = summarize(results)
    print_report(summary)

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(summary, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"\n结果已写入 {args.output}")


if __name__ == "__main__":
    asyncio.run(main())
