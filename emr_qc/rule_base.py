"""规则引擎核心 —— 规则基类、规则上下文、规则注册表。

设计：所有质控规则(无论 JSON DSL 还是 Python 代码实现)都产出 Issue 列表。
规则按 Category 分类，引擎统一调度。注册表支持按来源/类别启停，便于
不同地区/医院按需裁剪规则集。
"""

from __future__ import annotations

import abc
from dataclasses import dataclass, field
from typing import Callable, Iterable, Optional

from .models import Category, Issue, MedicalRecord, Severity


@dataclass
class RuleContext:
    """规则执行上下文。

    携带可配置参数(如时限阈值，不同地区可能不同)与开关，规则从此处
    读取阈值而非硬编码，便于地区性细则覆盖国标默认值。
    """

    params: dict = field(default_factory=dict)

    def threshold(self, key: str, default):
        return self.params.get(key, default)


class Rule(abc.ABC):
    """质控规则抽象基类。

    子类(或 DSL 包装类)实现 ``evaluate``，返回 0 个或多个 Issue。
    每条规则声明自身的 id / 类别 / 默认严重程度 / 法规依据。
    """

    rule_id: str = ""
    title: str = ""
    category: Category = Category.COMPLETENESS
    severity: Severity = Severity.MAJOR
    source: str = ""        # 规则依据的法规/标准条款
    enabled: bool = True

    @abc.abstractmethod
    def evaluate(self, record: MedicalRecord, ctx: RuleContext) -> Iterable[Issue]:
        """对一份病历执行检查，产出缺陷。"""
        raise NotImplementedError

    # 便捷构造 Issue，自动回填规则元信息
    def issue(
        self,
        detail: str = "",
        location: str = "",
        suggestion: str = "",
        *,
        severity: Optional[Severity] = None,
        title: Optional[str] = None,
    ) -> Issue:
        return Issue(
            rule_id=self.rule_id,
            title=title or self.title,
            category=self.category,
            severity=severity or self.severity,
            detail=detail,
            location=location,
            source=self.source,
            suggestion=suggestion,
        )

    def __repr__(self) -> str:  # pragma: no cover - 便于调试
        return f"<Rule {self.rule_id} {self.title!r} {self.category.value}>"


class FunctionRule(Rule):
    """把普通函数包装为规则，用于简洁地实现复杂 Python 逻辑规则。

    被检查函数签名: ``fn(record, ctx, rule) -> Iterable[Issue]``。
    """

    def __init__(
        self,
        rule_id: str,
        title: str,
        category: Category,
        severity: Severity,
        source: str,
        fn: Callable[[MedicalRecord, RuleContext, "FunctionRule"], Iterable[Issue]],
    ) -> None:
        self.rule_id = rule_id
        self.title = title
        self.category = category
        self.severity = severity
        self.source = source
        self._fn = fn

    def evaluate(self, record: MedicalRecord, ctx: RuleContext) -> Iterable[Issue]:
        return self._fn(record, ctx, self)


class RuleRegistry:
    """规则注册表。维护规则集合，支持注册、查询、按类别/ID 启停。"""

    def __init__(self) -> None:
        self._rules: dict[str, Rule] = {}

    def register(self, rule: Rule) -> Rule:
        if not rule.rule_id:
            raise ValueError("规则必须有 rule_id")
        if rule.rule_id in self._rules:
            raise ValueError(f"规则ID重复: {rule.rule_id}")
        self._rules[rule.rule_id] = rule
        return rule

    def register_all(self, rules: Iterable[Rule]) -> None:
        for r in rules:
            self.register(r)

    def get(self, rule_id: str) -> Optional[Rule]:
        return self._rules.get(rule_id)

    def all(self) -> list[Rule]:
        return list(self._rules.values())

    def enabled_rules(self) -> list[Rule]:
        return [r for r in self._rules.values() if r.enabled]

    def by_category(self, category: Category) -> list[Rule]:
        return [r for r in self._rules.values() if r.category == category]

    def disable(self, *rule_ids: str) -> None:
        for rid in rule_ids:
            if rid in self._rules:
                self._rules[rid].enabled = False

    def enable_only(self, rule_ids: Iterable[str]) -> None:
        keep = set(rule_ids)
        for rid, rule in self._rules.items():
            rule.enabled = rid in keep

    def __len__(self) -> int:
        return len(self._rules)
