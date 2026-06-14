"""质控引擎 —— 编排规则执行、汇总缺陷、计算病历评级。

引擎职责:
  1. 装载规则(DSL 规则 + 内置 Python 规则)到注册表
  2. 对每份病历执行所有启用规则，收集 Issue
  3. 依据缺陷严重程度计算百分制得分与病案评级(甲/乙/丙)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from .builtin_rules import build_builtin_rules
from .models import Category, Issue, MedicalRecord, Severity
from .rule_base import Rule, RuleContext, RuleRegistry
from .rules_dsl import load_rules_from_file

# 默认国标规则文件位置(相对项目根)
_DEFAULT_RULES = Path(__file__).resolve().parent.parent / "data" / "rules" / "national_rules.json"


@dataclass
class QCResult:
    """单份病历的质控结果。"""

    record_id: str
    issues: list[Issue] = field(default_factory=list)
    score: float = 100.0
    grade: str = "甲"           # 甲级/乙级/丙级
    rules_run: int = 0

    def issues_by_category(self) -> dict[str, list[Issue]]:
        out: dict[str, list[Issue]] = {}
        for iss in self.issues:
            out.setdefault(iss.category.value, []).append(iss)
        return out

    def issues_by_severity(self) -> dict[str, list[Issue]]:
        out: dict[str, list[Issue]] = {}
        for iss in self.issues:
            out.setdefault(iss.severity.value, []).append(iss)
        return out

    def to_dict(self) -> dict:
        return {
            "record_id": self.record_id,
            "score": round(self.score, 1),
            "grade": self.grade,
            "rules_run": self.rules_run,
            "issue_count": len(self.issues),
            "issues": [i.to_dict() for i in self.issues],
        }


class QCEngine:
    """电子病历质控引擎。"""

    def __init__(
        self,
        registry: Optional[RuleRegistry] = None,
        ctx: Optional[RuleContext] = None,
    ) -> None:
        self.registry = registry or RuleRegistry()
        self.ctx = ctx or RuleContext()

    # ---- 工厂方法: 装载默认(国标 + 内置)规则集 ----
    @classmethod
    def with_default_rules(
        cls,
        rules_file: Optional[str | Path] = None,
        ctx: Optional[RuleContext] = None,
    ) -> "QCEngine":
        registry = RuleRegistry()
        path = Path(rules_file) if rules_file else _DEFAULT_RULES
        if path.exists():
            registry.register_all(load_rules_from_file(path))
        registry.register_all(build_builtin_rules())
        return cls(registry=registry, ctx=ctx)

    def add_rules(self, rules: list[Rule]) -> None:
        self.registry.register_all(rules)

    # ---- 核心: 质控单份病历 ----
    def check(self, record: MedicalRecord) -> QCResult:
        result = QCResult(record_id=record.record_id)
        rules = self.registry.enabled_rules()
        result.rules_run = len(rules)
        for rule in rules:
            try:
                for issue in rule.evaluate(record, self.ctx):
                    result.issues.append(issue)
            except Exception as exc:  # 单条规则异常不应中断整体质控
                result.issues.append(
                    Issue(
                        rule_id=rule.rule_id,
                        title=f"规则执行异常: {rule.title}",
                        category=rule.category,
                        severity=Severity.INFO,
                        detail=f"规则 {rule.rule_id} 执行出错: {exc}",
                    )
                )
        self._score(result)
        return result

    def check_many(self, records: list[MedicalRecord]) -> list[QCResult]:
        return [self.check(r) for r in records]

    # ---- 评分与评级 ----
    def _score(self, result: QCResult) -> None:
        """百分制扣分: 100 - Σ缺陷权重，下限 0。

        评级规则(参考病案评级惯例，可由地区调整):
          甲级: 得分 >= 90 且 无严重缺陷
          乙级: 75 <= 得分 < 90 或 有严重缺陷但得分>=75
          丙级: 得分 < 75
        """
        deduction = sum(i.severity.weight for i in result.issues)
        result.score = max(0.0, 100.0 - deduction)
        has_critical = any(i.severity == Severity.CRITICAL for i in result.issues)
        if result.score >= 90 and not has_critical:
            result.grade = "甲"
        elif result.score >= 75:
            result.grade = "乙"
        else:
            result.grade = "丙"
