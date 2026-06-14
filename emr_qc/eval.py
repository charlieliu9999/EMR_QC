"""评测框架 —— 计算质控系统的 precision、recall、F1。

对比系统检出的缺陷(predicted rule_ids)与 ground truth(expected rule_ids)，
按规则ID对齐计算指标。支持整体指标与按类别/严重程度细分指标。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

from .dataset import LabeledRecord
from .engine import QCEngine, QCResult


@dataclass
class EvalMetrics:
    """评测指标。"""

    tp: int = 0  # True Positive: 正确检出
    fp: int = 0  # False Positive: 误报
    fn: int = 0  # False Negative: 漏检

    @property
    def precision(self) -> float:
        """准确率: TP / (TP + FP)，检出的缺陷中多少是真的。"""
        denom = self.tp + self.fp
        return self.tp / denom if denom > 0 else 0.0

    @property
    def recall(self) -> float:
        """召回率: TP / (TP + FN)，真实缺陷中多少被检出。"""
        denom = self.tp + self.fn
        return self.tp / denom if denom > 0 else 0.0

    @property
    def f1(self) -> float:
        """F1-score: 2 * P * R / (P + R)，综合指标。"""
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if (p + r) > 0 else 0.0

    def __add__(self, other: EvalMetrics) -> EvalMetrics:
        return EvalMetrics(
            tp=self.tp + other.tp,
            fp=self.fp + other.fp,
            fn=self.fn + other.fn,
        )

    def to_dict(self) -> dict:
        return {
            "tp": self.tp, "fp": self.fp, "fn": self.fn,
            "precision": round(self.precision, 4),
            "recall": round(self.recall, 4),
            "f1": round(self.f1, 4),
        }


@dataclass
class EvalReport:
    """评测报告。"""

    overall: EvalMetrics = field(default_factory=EvalMetrics)
    by_category: dict[str, EvalMetrics] = field(default_factory=dict)
    by_severity: dict[str, EvalMetrics] = field(default_factory=dict)
    samples_count: int = 0
    details: list[dict] = field(default_factory=list)  # 每份病历的明细

    def to_dict(self) -> dict:
        return {
            "samples_count": self.samples_count,
            "overall": self.overall.to_dict(),
            "by_category": {k: v.to_dict() for k, v in self.by_category.items()},
            "by_severity": {k: v.to_dict() for k, v in self.by_severity.items()},
            "details": self.details,
        }


def evaluate(
    engine: QCEngine,
    labeled_records: Iterable[LabeledRecord],
) -> EvalReport:
    """对标注数据集执行评测。

    逻辑: 对每份 LabeledRecord，运行质控引擎，对比 predicted vs expected rule_ids。
    TP: predicted ∩ expected
    FP: predicted - expected
    FN: expected - predicted
    """
    report = EvalReport()
    for sample in labeled_records:
        report.samples_count += 1
        result = engine.check(sample.record)
        predicted = {iss.rule_id for iss in result.issues}
        expected = sample.expected_rule_ids

        tp_ids = predicted & expected
        fp_ids = predicted - expected
        fn_ids = expected - predicted

        sample_metric = EvalMetrics(tp=len(tp_ids), fp=len(fp_ids), fn=len(fn_ids))
        report.overall += sample_metric

        # 按类别/严重程度统计(依据触发规则的属性)
        for iss in result.issues:
            cat = iss.category.value
            sev = iss.severity.value
            if iss.rule_id in tp_ids:
                report.by_category.setdefault(cat, EvalMetrics()).tp += 1
                report.by_severity.setdefault(sev, EvalMetrics()).tp += 1
            elif iss.rule_id in fp_ids:
                report.by_category.setdefault(cat, EvalMetrics()).fp += 1
                report.by_severity.setdefault(sev, EvalMetrics()).fp += 1

        # FN 需要从 expected 规则反查类别(需引擎注册表)
        for rid in fn_ids:
            rule = engine.registry.get(rid)
            if rule:
                cat = rule.category.value
                sev = rule.severity.value
                report.by_category.setdefault(cat, EvalMetrics()).fn += 1
                report.by_severity.setdefault(sev, EvalMetrics()).fn += 1

        # 记录明细
        report.details.append({
            "record_id": sample.record.record_id,
            "note": sample.note,
            "expected": sorted(expected),
            "predicted": sorted(predicted),
            "tp": sorted(tp_ids),
            "fp": sorted(fp_ids),
            "fn": sorted(fn_ids),
            "precision": sample_metric.precision,
            "recall": sample_metric.recall,
            "f1": sample_metric.f1,
        })

    return report


def render_eval_report(report: EvalReport) -> str:
    """渲染评测报告为可读文本。"""
    lines = ["=" * 64, "质控系统评测报告", "=" * 64]
    lines.append(f"测试样本数: {report.samples_count}")
    lines.append("")
    lines.append("【整体指标】")
    lines.append(f"  Precision: {report.overall.precision:.2%}  (TP={report.overall.tp}, FP={report.overall.fp})")
    lines.append(f"  Recall:    {report.overall.recall:.2%}  (TP={report.overall.tp}, FN={report.overall.fn})")
    lines.append(f"  F1-Score:  {report.overall.f1:.2%}")
    lines.append("")

    if report.by_category:
        lines.append("【按类别细分】")
        for cat, m in sorted(report.by_category.items()):
            lines.append(f"  {cat:8s}  P={m.precision:.2%} R={m.recall:.2%} F1={m.f1:.2%}")
        lines.append("")

    if report.by_severity:
        lines.append("【按严重程度细分】")
        for sev, m in sorted(report.by_severity.items()):
            lines.append(f"  {sev:8s}  P={m.precision:.2%} R={m.recall:.2%} F1={m.f1:.2%}")
        lines.append("")

    lines.append("【各样本明细】")
    for d in report.details:
        lines.append(f"  {d['record_id']:16s}  P={d['precision']:.2f} R={d['recall']:.2f} F1={d['f1']:.2f}  {d['note']}")
        if d['fp']:
            lines.append(f"    误报(FP): {', '.join(d['fp'])}")
        if d['fn']:
            lines.append(f"    漏检(FN): {', '.join(d['fn'])}")
    lines.append("=" * 64)
    return "\n".join(lines)
