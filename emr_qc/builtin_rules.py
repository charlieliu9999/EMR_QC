"""内置复杂规则 —— 需要临床逻辑或跨文书推理、DSL 难以表达的规则。

这些规则用 Python 实现，主要覆盖"一致性"(逻辑矛盾、交叉验证)与
"医疗安全"维度。每条规则附法规依据。
"""

from __future__ import annotations

from datetime import timedelta
from typing import Iterable

from .models import Category, Issue, MedicalRecord, Severity
from .rule_base import FunctionRule, Rule, RuleContext

# 性别专属诊断词表(简化示范，可外置为词典文件由地区扩展)
_FEMALE_ONLY = ["妊娠", "子宫", "卵巢", "宫颈", "阴道", "产", "月经", "盆腔炎", "乳腺"]
_MALE_ONLY = ["前列腺", "睾丸", "阴茎", "精囊", "包皮"]


def _gender_consistency(record: MedicalRecord, ctx: RuleContext, rule: Rule) -> Iterable[Issue]:
    """诊断与患者性别一致性: 男性出现女性专属诊断(或反之)即缺陷。"""
    if not record.gender:
        return
    for diag in record.diagnoses:
        name = diag.name or ""
        if record.gender == "男":
            for kw in _FEMALE_ONLY:
                if kw in name:
                    yield rule.issue(
                        detail=f"男性患者出现女性相关诊断“{diag.name}”，疑似性别/诊断录入错误",
                        location=f"诊断.{diag.name}",
                        suggestion="核对患者性别与诊断",
                    )
                    break
        elif record.gender == "女":
            for kw in _MALE_ONLY:
                if kw in name:
                    yield rule.issue(
                        detail=f"女性患者出现男性相关诊断“{diag.name}”，疑似性别/诊断录入错误",
                        location=f"诊断.{diag.name}",
                        suggestion="核对患者性别与诊断",
                    )
                    break


def _primary_diagnosis_unique(record: MedicalRecord, ctx: RuleContext, rule: Rule) -> Iterable[Issue]:
    """病案首页主要诊断有且仅有一个。"""
    if not record.diagnoses:
        return
    primaries = [d for d in record.diagnoses if d.is_primary]
    if len(primaries) == 0:
        yield rule.issue(
            detail="病案首页未指定主要诊断",
            location="病案首页.主要诊断",
            suggestion="按主要诊断选择原则确定唯一主要诊断",
        )
    elif len(primaries) > 1:
        names = "、".join(d.name for d in primaries)
        yield rule.issue(
            detail=f"病案首页存在多个主要诊断: {names}",
            location="病案首页.主要诊断",
            suggestion="主要诊断应唯一",
        )


def _admission_before_discharge(record: MedicalRecord, ctx: RuleContext, rule: Rule) -> Iterable[Issue]:
    """时间逻辑: 出院时间不得早于入院时间。"""
    if record.admission_time and record.discharge_time:
        if record.discharge_time < record.admission_time:
            yield rule.issue(
                detail=(
                    f"出院时间({record.discharge_time:%Y-%m-%d %H:%M})"
                    f"早于入院时间({record.admission_time:%Y-%m-%d %H:%M})"
                ),
                location="病案首页.入出院时间",
                suggestion="核对入院/出院时间",
            )


def _doc_time_within_stay(record: MedicalRecord, ctx: RuleContext, rule: Rule) -> Iterable[Issue]:
    """文书记录时间应落在住院期间(入院~出院+合理缓冲)。"""
    if not record.admission_time:
        return
    buffer = timedelta(hours=ctx.threshold("discharge_doc_buffer_hours", 72))
    lower = record.admission_time - timedelta(hours=2)  # 允许入院前小幅录入
    upper = (record.discharge_time + buffer) if record.discharge_time else None
    for doc in record.documents:
        if doc.created_at is None:
            continue
        if doc.created_at < lower:
            yield rule.issue(
                detail=f"{doc.doc_type}记录时间 {doc.created_at:%Y-%m-%d %H:%M} 早于入院时间",
                location=f"{doc.doc_type}.时间",
                suggestion="核对文书记录时间",
            )
        elif upper and doc.created_at > upper:
            yield rule.issue(
                detail=f"{doc.doc_type}记录时间 {doc.created_at:%Y-%m-%d %H:%M} 晚于出院后合理期限",
                location=f"{doc.doc_type}.时间",
                suggestion="核对文书记录时间",
            )


def _operation_consent_required(record: MedicalRecord, ctx: RuleContext, rule: Rule) -> Iterable[Issue]:
    """医疗安全: 有手术记录则必须有手术知情同意书。"""
    if record.has_doc("手术记录") and not record.has_doc("手术同意书"):
        yield rule.issue(
            detail="存在手术记录但缺少手术同意书(知情同意缺失)",
            location="手术同意书",
            suggestion="按《医疗机构管理条例》补齐手术知情同意文件",
        )


def _operation_record_timeliness(record: MedicalRecord, ctx: RuleContext, rule: Rule) -> Iterable[Issue]:
    """时效性: 术后首次病程记录应在术后即时完成，手术记录应24h内完成。

    这里检查手术记录是否在对应手术同意书签署之后(逻辑顺序)。
    """
    op_consent = record.first_doc("手术同意书")
    op_record = record.first_doc("手术记录")
    if op_consent and op_record and op_consent.created_at and op_record.created_at:
        if op_record.created_at < op_consent.created_at:
            yield rule.issue(
                detail="手术记录时间早于手术同意书签署时间，时间逻辑矛盾",
                location="手术记录.时间",
                suggestion="核对手术相关文书时间顺序",
            )


def build_builtin_rules() -> list[Rule]:
    """构造全部内置 Python 规则。"""
    return [
        FunctionRule(
            "QC-CONS-001", "诊断与性别一致性", Category.CONSISTENCY, Severity.MAJOR,
            "《住院病案首页数据填写质量规范(暂行)》(国卫办医发〔2016〕24号)",
            _gender_consistency,
        ),
        FunctionRule(
            "QC-CONS-002", "主要诊断唯一性", Category.CONSISTENCY, Severity.MAJOR,
            "《住院病案首页数据填写质量规范(暂行)》主要诊断选择原则",
            _primary_diagnosis_unique,
        ),
        FunctionRule(
            "QC-CONS-003", "入出院时间逻辑", Category.CONSISTENCY, Severity.CRITICAL,
            "《病历书写基本规范》第三条(及时、准确)",
            _admission_before_discharge,
        ),
        FunctionRule(
            "QC-CONS-004", "文书时间落在住院期间", Category.CONSISTENCY, Severity.MINOR,
            "《病历书写基本规范》第三条",
            _doc_time_within_stay,
        ),
        FunctionRule(
            "QC-SAFE-001", "手术知情同意完整性", Category.SAFETY, Severity.CRITICAL,
            "《医疗机构管理条例》第三十三条/《病历书写基本规范》第十条",
            _operation_consent_required,
        ),
        FunctionRule(
            "QC-SAFE-002", "手术文书时间顺序", Category.SAFETY, Severity.MAJOR,
            "《病历书写基本规范》第二十九条",
            _operation_record_timeliness,
        ),
    ]
