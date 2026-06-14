#!/usr/bin/env python3
"""命令行入口 —— 质控系统的 CLI。

支持的操作:
  check    对单份或批量病历执行质控
  eval     在标注数据集上运行评测
  rules    列出所有已注册规则

示例:
  python -m emr_qc.cli eval                    # 运行评测
  python -m emr_qc.cli check --demo            # 对demo数据质控
  python -m emr_qc.cli rules --category 时效性  # 列出时效性规则
"""

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .dataset import build_dataset
from .engine import QCEngine
from .eval import evaluate, render_eval_report
from .report import render_batch_summary, render_json, render_text


def cmd_check(args) -> int:
    """执行质控命令。"""
    engine = QCEngine.with_default_rules()

    if args.demo:
        # 使用内置数据集作为演示
        print("使用内置演示数据集...")
        labeled = build_dataset()
        records = [lr.record for lr in labeled]
    else:
        print("暂不支持从外部加载病历，请使用 --demo 或实现 JSON 加载器", file=sys.stderr)
        return 1

    results = engine.check_many(records)

    if args.output:
        out = Path(args.output)
        if args.format == "json":
            out.write_text(json.dumps([r.to_dict() for r in results], ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"质控结果已输出到: {out}")
        else:
            lines = [render_text(r) for r in results]
            lines.append("\n" + render_batch_summary(results))
            out.write_text("\n\n".join(lines), encoding="utf-8")
            print(f"质控报告已输出到: {out}")
    else:
        # 输出到标准输出
        if args.format == "json":
            print(json.dumps([r.to_dict() for r in results], ensure_ascii=False, indent=2))
        else:
            for r in results:
                print(render_text(r))
                print()
            print(render_batch_summary(results))

    return 0


def cmd_eval(args) -> int:
    """运行评测命令。"""
    engine = QCEngine.with_default_rules()
    dataset = build_dataset()

    print(f"加载标注数据集: {len(dataset)} 份病历")
    report = evaluate(engine, dataset)

    text_report = render_eval_report(report)

    if args.output:
        out = Path(args.output)
        if args.format == "json":
            out.write_text(json.dumps(report.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        else:
            out.write_text(text_report, encoding="utf-8")
        print(f"评测报告已输出到: {out}")
    else:
        print(text_report)

    # 如果 F1 < 0.8 返回失败(CI集成)
    if report.overall.f1 < 0.8:
        print(f"\n警告: 整体 F1={report.overall.f1:.2%} 低于 0.8 阈值", file=sys.stderr)
        return 1

    return 0


def cmd_rules(args) -> int:
    """列出所有规则。"""
    engine = QCEngine.with_default_rules()
    rules = engine.registry.all()

    if args.category:
        rules = [r for r in rules if r.category.value == args.category]

    print(f"共 {len(rules)} 条规则:")
    for r in sorted(rules, key=lambda x: x.rule_id):
        status = "✓" if r.enabled else "✗"
        print(f"  {status} {r.rule_id:16s}  [{r.category.value:6s}] [{r.severity.value:8s}]  {r.title}")
        if args.verbose and r.source:
            print(f"      依据: {r.source}")

    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="emr_qc",
        description="中国电子病历质控系统 —— 零依赖、基于国标的质控引擎",
    )
    parser.add_argument("--version", action="version", version=f"emr_qc {__version__}")

    subparsers = parser.add_subparsers(dest="command", help="可用命令")

    # check 子命令
    check_parser = subparsers.add_parser("check", help="执行质控")
    check_parser.add_argument("--demo", action="store_true", help="使用内置演示数据集")
    check_parser.add_argument("-o", "--output", help="输出文件路径")
    check_parser.add_argument("-f", "--format", choices=["text", "json"], default="text", help="输出格式")

    # eval 子命令
    eval_parser = subparsers.add_parser("eval", help="运行评测")
    eval_parser.add_argument("-o", "--output", help="输出文件路径")
    eval_parser.add_argument("-f", "--format", choices=["text", "json"], default="text", help="输出格式")

    # rules 子命令
    rules_parser = subparsers.add_parser("rules", help="列出规则")
    rules_parser.add_argument("-c", "--category", help="按类别过滤(完整性/时效性/一致性/规范性/医疗安全)")
    rules_parser.add_argument("-v", "--verbose", action="store_true", help="显示规则详细信息")

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        return 1

    if args.command == "check":
        return cmd_check(args)
    elif args.command == "eval":
        return cmd_eval(args)
    elif args.command == "rules":
        return cmd_rules(args)
    else:
        print(f"未知命令: {args.command}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
