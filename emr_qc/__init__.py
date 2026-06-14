"""emr_qc —— 中国电子病历(EMR)质控系统。

一个零依赖(纯标准库)的电子病历质量控制引擎，依据国家卫健委
《病历书写基本规范》《电子病历应用管理规范(试行)》《住院病案首页
数据填写质量规范》等标准，对运行病历与归档病历进行自动化质控。

模块结构::

    models       核心数据模型(病历/文书/签名/医嘱/质控缺陷)
    rule_base    规则基类、严重程度/分类枚举、规则注册表
    rules_dsl    声明式规则(JSON DSL)加载与执行
    builtin_rules 复杂逻辑规则(Python 实现)
    engine       质控引擎(编排规则执行、汇总缺陷、评分)
    report       质控报告生成(文本/JSON/统计)
    cli          命令行入口
    eval/        评测框架(precision/recall/F1)
"""

__version__ = "0.1.0"

from .models import (
    MedicalRecord,
    Document,
    Signature,
    Order,
    Diagnosis,
    Issue,
    Severity,
    Category,
)
from .engine import QCEngine

__all__ = [
    "MedicalRecord",
    "Document",
    "Signature",
    "Order",
    "Diagnosis",
    "Issue",
    "Severity",
    "Category",
    "QCEngine",
    "__version__",
]
