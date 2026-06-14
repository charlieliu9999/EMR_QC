"""核心数据模型 —— 电子病历的结构化表示。

设计目标：用最小但足够表达国标质控规则的字段，对真实 HIS/EMR 数据
建模。所有时间统一用 datetime；缺失值用 None 显式表达(质控关注"是否
缺失")。本模块纯标准库实现。
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional


class Severity(enum.Enum):
    """缺陷严重程度。对应病案评级中的扣分权重。"""

    CRITICAL = "严重缺陷"   # 直接导致病历降级(乙级/丙级)
    MAJOR = "主要缺陷"      # 较大扣分
    MINOR = "一般缺陷"      # 轻微扣分
    INFO = "提示"           # 仅提示，不扣分

    @property
    def weight(self) -> float:
        """缺陷扣分权重(百分制基准)。"""
        return {
            Severity.CRITICAL: 10.0,
            Severity.MAJOR: 5.0,
            Severity.MINOR: 2.0,
            Severity.INFO: 0.0,
        }[self]


class Category(enum.Enum):
    """质控规则分类(四大维度 + 安全同质性)。"""

    COMPLETENESS = "完整性"   # 必填项、签名缺失
    TIMELINESS = "时效性"     # 时限要求(24h入院记录等)
    CONSISTENCY = "一致性"    # 逻辑矛盾、交叉验证
    NORMATIVITY = "规范性"    # 术语、格式、签名规范
    SAFETY = "医疗安全"       # 知情同意、危急值等


@dataclass
class Signature:
    """文书签名(医师/上级医师/患者等)。"""

    signer: Optional[str] = None        # 签名人姓名
    role: Optional[str] = None          # 角色: 住院医师/主治/副主任/患者...
    signed_at: Optional[datetime] = None  # 签名时间
    is_handwritten: bool = False        # 是否手写(电子病历应电子签名)
    title: Optional[str] = None         # 职称


@dataclass
class Diagnosis:
    """诊断条目(用于病案首页与病程一致性校验)。"""

    name: str                           # 诊断名称
    icd_code: Optional[str] = None      # ICD-10 编码
    diag_type: str = "其他"             # 主要诊断/其他诊断/入院诊断/出院诊断
    is_primary: bool = False            # 是否主要诊断


@dataclass
class Order:
    """医嘱条目。"""

    content: str                        # 医嘱内容
    order_type: str = "长期"            # 长期/临时
    ordered_at: Optional[datetime] = None
    doctor: Optional[str] = None        # 开嘱医师
    nurse_exec: Optional[str] = None    # 执行护士
    is_signed: bool = False


@dataclass
class Document:
    """病历文书(入院记录/首次病程/查房记录/手术记录等)的通用模型。

    用 doc_type 区分文书类型；fields 存放该类文书的结构化内容，
    便于规则按"文书类型 + 字段名"做完整性/规范性检查，而不必为每种
    文书定义一个类。
    """

    doc_type: str                                  # 文书类型(标准名称)
    created_at: Optional[datetime] = None          # 文书完成/记录时间
    author: Optional[Signature] = None             # 记录医师签名
    reviewer: Optional[Signature] = None           # 上级医师审签
    fields: dict[str, Any] = field(default_factory=dict)  # 结构化内容字段
    text: str = ""                                 # 自由文本内容(用于NLP/术语检查)

    def get(self, key: str, default: Any = None) -> Any:
        return self.fields.get(key, default)

    def has(self, key: str) -> bool:
        """字段存在且非空(空字符串/空白视为缺失)。"""
        v = self.fields.get(key)
        if v is None:
            return False
        if isinstance(v, str) and not v.strip():
            return False
        return True


@dataclass
class MedicalRecord:
    """一份完整住院病历(运行病历或归档病历)。

    聚合病案首页关键信息、各类文书、诊断、医嘱。质控引擎以此为输入。
    """

    record_id: str                                 # 病历号/住院号
    patient_name: Optional[str] = None
    gender: Optional[str] = None                   # 男/女
    age: Optional[int] = None
    admission_time: Optional[datetime] = None      # 入院时间
    discharge_time: Optional[datetime] = None      # 出院时间
    department: Optional[str] = None               # 科室
    attending_doctor: Optional[str] = None         # 主治医师

    documents: list[Document] = field(default_factory=list)
    diagnoses: list[Diagnosis] = field(default_factory=list)
    orders: list[Order] = field(default_factory=list)

    # 病案首页字段(home_page): 单独存放便于首页质控
    home_page: dict[str, Any] = field(default_factory=dict)

    status: str = "归档"                            # 运行/归档

    # ---- 查询便捷方法 ----
    def docs_of(self, doc_type: str) -> list[Document]:
        """取指定类型的全部文书。"""
        return [d for d in self.documents if d.doc_type == doc_type]

    def first_doc(self, doc_type: str) -> Optional[Document]:
        """取指定类型的首个文书(按时间)。"""
        docs = sorted(
            self.docs_of(doc_type),
            key=lambda d: d.created_at or datetime.max,
        )
        return docs[0] if docs else None

    def has_doc(self, doc_type: str) -> bool:
        return any(d.doc_type == doc_type for d in self.documents)

    def primary_diagnosis(self) -> Optional[Diagnosis]:
        for d in self.diagnoses:
            if d.is_primary:
                return d
        return None

    @property
    def length_of_stay_hours(self) -> Optional[float]:
        if self.admission_time and self.discharge_time:
            return (self.discharge_time - self.admission_time).total_seconds() / 3600.0
        return None


@dataclass
class Issue:
    """一条质控缺陷(规则命中的结果)。

    rule_id 用于与评测 ground truth 对齐；location 指明缺陷所在文书，
    便于质控人员定位。
    """

    rule_id: str                        # 触发规则ID(如 QC-COMP-001)
    title: str                          # 缺陷简述
    category: Category
    severity: Severity
    detail: str = ""                    # 详细说明(含实测值/期望值)
    location: str = ""                  # 缺陷位置(文书类型/字段)
    source: str = ""                    # 规则依据(法规/标准条款)
    suggestion: str = ""                # 整改建议

    def to_dict(self) -> dict[str, Any]:
        return {
            "rule_id": self.rule_id,
            "title": self.title,
            "category": self.category.value,
            "severity": self.severity.value,
            "weight": self.severity.weight,
            "detail": self.detail,
            "location": self.location,
            "source": self.source,
            "suggestion": self.suggestion,
        }
