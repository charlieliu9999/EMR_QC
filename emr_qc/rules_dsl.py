"""声明式规则 DSL —— 用 JSON 描述质控规则，无需写代码即可扩展。

为什么用 JSON 而非 YAML: 保证零外部依赖(标准库自带 json)，医院内网
离线部署无需 pip。DSL 表达力覆盖完整性/时效性/简单一致性/规范性四类
最常见规则；复杂临床逻辑由 builtin_rules.py 的 Python 规则承担。

DSL 规则对象字段::

    id        规则唯一ID(如 QC-COMP-001)
    title     规则名称
    category  完整性|时效性|一致性|规范性|医疗安全
    severity  严重缺陷|主要缺陷|一般缺陷|提示
    source    法规依据条款
    check     检查类型与参数(见下)

支持的 check.type::

    record_field_required   病历顶层字段必填(如 admission_time)
    doc_required            必须存在某类文书(如 入院记录)
    doc_field_required      某类文书的某字段必填(如 入院记录.主诉)
    signature_required      某类文书必须有医师/上级签名
    timeliness              时限: 文书完成时间 - 基准时间 <= 阈值小时
    text_forbidden          文书文本中禁止出现的词(如占位符"XXX")
    text_pattern_required   文书文本须匹配正则(如出院记录须含"出院诊断")
"""

from __future__ import annotations

import json
import re
from datetime import timedelta
from pathlib import Path
from typing import Any, Iterable

from .models import Category, Issue, MedicalRecord, Severity
from .rule_base import Rule, RuleContext

_CATEGORY_MAP = {c.value: c for c in Category}
_SEVERITY_MAP = {s.value: s for s in Severity}


class DSLRule(Rule):
    """由 JSON 规则定义实例化的规则。根据 check.type 分派检查逻辑。"""

    def __init__(self, spec: dict[str, Any]) -> None:
        self.rule_id = spec["id"]
        self.title = spec["title"]
        self.category = _CATEGORY_MAP[spec["category"]]
        self.severity = _SEVERITY_MAP[spec["severity"]]
        self.source = spec.get("source", "")
        self.enabled = spec.get("enabled", True)
        self.check = spec["check"]
        self.suggestion = spec.get("suggestion", "")

    def evaluate(self, record: MedicalRecord, ctx: RuleContext) -> Iterable[Issue]:
        handler = getattr(self, f"_check_{self.check['type']}", None)
        if handler is None:
            raise ValueError(f"未知 check 类型: {self.check['type']} (规则 {self.rule_id})")
        return handler(record, ctx)

    # ---- 各类检查实现 ----
    def _check_record_field_required(self, record, ctx):
        field = self.check["field"]
        label = self.check.get("label", field)
        value = getattr(record, field, None)
        if value is None or (isinstance(value, str) and not value.strip()):
            yield self.issue(
                detail=f"病历缺少必填项: {label}",
                location=f"病案首页.{label}",
                suggestion=self.suggestion or f"请补充{label}",
            )

    def _check_doc_required(self, record, ctx):
        doc_type = self.check["doc_type"]
        if not record.has_doc(doc_type):
            yield self.issue(
                detail=f"缺少必需文书: {doc_type}",
                location=doc_type,
                suggestion=self.suggestion or f"请补写{doc_type}",
            )

    def _check_doc_field_required(self, record, ctx):
        doc_type = self.check["doc_type"]
        field = self.check["field"]
        docs = record.docs_of(doc_type)
        if not docs:
            return  # 文书是否存在由 doc_required 规则负责
        for idx, doc in enumerate(docs, 1):
            if not doc.has(field):
                yield self.issue(
                    detail=f"{doc_type}缺少必填内容: {field}",
                    location=f"{doc_type}#{idx}.{field}",
                    suggestion=self.suggestion or f"请补充{field}",
                )

    def _check_signature_required(self, record, ctx):
        doc_type = self.check["doc_type"]
        which = self.check.get("which", "author")  # author|reviewer
        label = "记录医师" if which == "author" else "上级医师"
        for idx, doc in enumerate(record.docs_of(doc_type), 1):
            sig = getattr(doc, which, None)
            if sig is None or not sig.signer:
                yield self.issue(
                    detail=f"{doc_type}缺少{label}签名",
                    location=f"{doc_type}#{idx}.签名",
                    suggestion=self.suggestion or f"请补{label}签名",
                )
            elif sig.is_handwritten and self.check.get("require_electronic", False):
                yield self.issue(
                    detail=f"{doc_type}{label}为手写签名，电子病历应使用可靠电子签名",
                    location=f"{doc_type}#{idx}.签名",
                    severity=Severity.MINOR,
                    suggestion="改用符合《电子签名法》的可靠电子签名",
                )

    def _check_timeliness(self, record, ctx):
        """时限检查: 目标文书完成时间 - 基准时间 <= 阈值(小时)。"""
        doc_type = self.check["doc_type"]
        base = self.check.get("base", "admission_time")  # 病历顶层时间字段
        hours = ctx.threshold(self.check.get("param_key", self.rule_id), self.check["hours"])
        base_time = getattr(record, base, None)
        if base_time is None:
            return  # 基准时间缺失，交由完整性规则处理
        doc = record.first_doc(doc_type)
        if doc is None or doc.created_at is None:
            return  # 文书缺失或无时间，交由其它规则处理
        limit = base_time + timedelta(hours=hours)
        if doc.created_at > limit:
            delay = (doc.created_at - limit).total_seconds() / 3600.0
            yield self.issue(
                detail=(
                    f"{doc_type}完成时间 {doc.created_at:%Y-%m-%d %H:%M} 超过"
                    f"规定时限({hours}小时)，超时约 {delay:.1f} 小时"
                ),
                location=f"{doc_type}.完成时间",
                suggestion=self.suggestion or f"{doc_type}应在{hours}小时内完成",
            )

    def _check_text_forbidden(self, record, ctx):
        doc_type = self.check["doc_type"]
        words = self.check["words"]
        for idx, doc in enumerate(record.docs_of(doc_type), 1):
            for w in words:
                if w in doc.text:
                    yield self.issue(
                        detail=f"{doc_type}文本含疑似占位符/不规范内容: “{w}”",
                        location=f"{doc_type}#{idx}",
                        suggestion=self.suggestion or "请删除占位符并填写真实内容",
                    )

    def _check_text_pattern_required(self, record, ctx):
        doc_type = self.check["doc_type"]
        pattern = re.compile(self.check["pattern"])
        label = self.check.get("label", self.check["pattern"])
        for idx, doc in enumerate(record.docs_of(doc_type), 1):
            if not pattern.search(doc.text):
                yield self.issue(
                    detail=f"{doc_type}缺少必要内容: {label}",
                    location=f"{doc_type}#{idx}",
                    suggestion=self.suggestion or f"请补充{label}",
                )


def load_rules_from_dict(specs: list[dict[str, Any]]) -> list[DSLRule]:
    return [DSLRule(s) for s in specs]


def load_rules_from_file(path: str | Path) -> list[DSLRule]:
    """从 JSON 文件加载规则集。文件为规则对象数组。"""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, dict) and "rules" in data:
        data = data["rules"]
    if not isinstance(data, list):
        raise ValueError("规则文件应为 JSON 数组或含 'rules' 键的对象")
    return load_rules_from_dict(data)
