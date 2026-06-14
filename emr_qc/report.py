"""质控报告生成 —— 把 QCResult 渲染为人类可读文本或结构化 JSON。"""

from __future__ import annotations

import json
from typing import Iterable

from .engine import QCResult
from .models import Severity

# 严重程度展示顺序
_SEV_ORDER = [Severity.CRITICAL, Severity.MAJOR, Severity.MINOR, Severity.INFO]


def render_text(result: QCResult) -> str:
    """渲染单份病历的文本质控报告。"""
    lines: list[str] = []
    lines.append("=" * 64)
    lines.append(f"电子病历质控报告  病历号: {result.record_id}")
    lines.append("=" * 64)
    lines.append(f"质控得分: {result.score:.1f} / 100    病案评级: {result.grade}级")
    lines.append(f"执行规则数: {result.rules_run}    检出缺陷数: {len(result.issues)}")
    lines.append("-" * 64)

    if not result.issues:
        lines.append("未检出质控缺陷。")
        lines.append("=" * 64)
        return "\n".join(lines)

    # 按严重程度统计
    by_sev = result.issues_by_severity()
    summary = "  ".join(
        f"{s.value}:{len(by_sev.get(s.value, []))}"
        for s in _SEV_ORDER
        if by_sev.get(s.value)
    )
    lines.append(f"缺陷分布: {summary}")
    lines.append("-" * 64)

    # 按严重程度分组列出
    idx = 0
    for sev in _SEV_ORDER:
        group = by_sev.get(sev.value, [])
        if not group:
            continue
        lines.append(f"\n【{sev.value}】({len(group)}项)")
        for iss in group:
            idx += 1
            lines.append(f"  {idx}. [{iss.rule_id}] {iss.title}  〔{iss.category.value}〕")
            if iss.detail:
                lines.append(f"     说明: {iss.detail}")
            if iss.location:
                lines.append(f"     位置: {iss.location}")
            if iss.suggestion:
                lines.append(f"     建议: {iss.suggestion}")
            if iss.source:
                lines.append(f"     依据: {iss.source}")
    lines.append("=" * 64)
    return "\n".join(lines)


def render_json(result: QCResult, indent: int = 2) -> str:
    return json.dumps(result.to_dict(), ensure_ascii=False, indent=indent)


def render_batch_summary(results: Iterable[QCResult]) -> str:
    """批量质控汇总(用于一批病历的总体统计)。"""
    results = list(results)
    total = len(results)
    if total == 0:
        return "无病历可质控。"

    grade_count = {"甲": 0, "乙": 0, "丙": 0}
    sev_count: dict[str, int] = {}
    rule_hit: dict[str, int] = {}
    total_issues = 0
    score_sum = 0.0

    for r in results:
        grade_count[r.grade] = grade_count.get(r.grade, 0) + 1
        score_sum += r.score
        total_issues += len(r.issues)
        for iss in r.issues:
            sev_count[iss.severity.value] = sev_count.get(iss.severity.value, 0) + 1
            rule_hit[f"{iss.rule_id} {iss.title}"] = rule_hit.get(f"{iss.rule_id} {iss.title}", 0) + 1

    lines: list[str] = []
    lines.append("#" * 64)
    lines.append(f"批量质控汇总  共 {total} 份病历")
    lines.append("#" * 64)
    lines.append(f"平均得分: {score_sum / total:.1f}")
    jia = grade_count.get("甲", 0)
    lines.append(
        f"评级分布: 甲级 {jia} ({jia/total*100:.0f}%)  "
        f"乙级 {grade_count.get('乙', 0)}  丙级 {grade_count.get('丙', 0)}"
    )
    lines.append(f"缺陷总数: {total_issues}")
    if sev_count:
        lines.append("严重程度分布: " + "  ".join(f"{k}:{v}" for k, v in sev_count.items()))

    # Top 高频缺陷
    if rule_hit:
        lines.append("-" * 64)
        lines.append("高频缺陷 Top 10:")
        top = sorted(rule_hit.items(), key=lambda kv: kv[1], reverse=True)[:10]
        for name, cnt in top:
            lines.append(f"  {cnt:>4}次  {name}")
    lines.append("#" * 64)
    return "\n".join(lines)
