"""合成病历数据集生成 —— 构造含"已知缺陷"的病历用于评测。

每份病历携带 expected_rule_ids: 该病历应触发的规则ID集合(ground truth)。
评测框架据此计算 precision/recall/F1。

为什么用合成数据: 真实病历涉及患者隐私(需脱敏与伦理审批)，无法直接使用。
合成数据可精确控制缺陷类型，覆盖每条规则的正/负样本，适合系统功能验证。
真实部署时应替换为经脱敏+IRB审批的院内数据。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from .models import (
    Diagnosis,
    Document,
    MedicalRecord,
    Signature,
)


@dataclass
class LabeledRecord:
    """带标注的病历样本。"""

    record: MedicalRecord
    expected_rule_ids: set[str] = field(default_factory=set)
    note: str = ""  # 该样本意图说明


def _sig(name: str, role: str, when: datetime, handwritten: bool = False) -> Signature:
    return Signature(signer=name, role=role, signed_at=when, is_handwritten=handwritten)


def _perfect_record() -> MedicalRecord:
    """一份合规的"满分"病历，作为负样本基准。"""
    adm = datetime(2026, 3, 1, 9, 0)
    dis = datetime(2026, 3, 6, 10, 0)
    rec = MedicalRecord(
        record_id="R-PERFECT-001",
        patient_name="张三",
        gender="男",
        age=45,
        admission_time=adm,
        discharge_time=dis,
        department="心血管内科",
        attending_doctor="李医生",
        diagnoses=[
            Diagnosis("急性心肌梗死", "I21.9", "出院诊断", is_primary=True),
            Diagnosis("高血压病", "I10", "其他诊断"),
        ],
    )
    rec.documents = [
        Document(
            "入院记录", created_at=adm + timedelta(hours=2),
            author=_sig("王医生", "住院医师", adm + timedelta(hours=2)),
            fields={
                "主诉": "胸痛3小时", "现病史": "患者3小时前突发胸骨后压榨样疼痛...",
                "既往史": "高血压病史10年", "体格检查": "BP160/95mmHg，心率88次/分...",
                "初步诊断": "急性心肌梗死",
            },
            text="主诉：胸痛3小时。现病史：患者3小时前突发胸痛。初步诊断：急性心肌梗死。",
        ),
        Document(
            "首次病程记录", created_at=adm + timedelta(hours=4),
            author=_sig("王医生", "住院医师", adm + timedelta(hours=4)),
            text="病例特点、诊断依据、鉴别诊断、诊疗计划齐全。",
        ),
        Document(
            "出院记录", created_at=dis + timedelta(hours=3),
            author=_sig("王医生", "住院医师", dis + timedelta(hours=3)),
            text="入院情况、诊疗经过、出院诊断：急性心肌梗死。出院医嘱齐全。",
        ),
    ]
    return rec


def _missing_admission_record() -> LabeledRecord:
    """缺入院记录(及其字段/签名/时效连带)。"""
    adm = datetime(2026, 3, 2, 8, 0)
    rec = MedicalRecord(
        record_id="R-DEFECT-001", patient_name="李四", gender="女", age=30,
        admission_time=adm, discharge_time=adm + timedelta(days=3),
        department="妇科",
        diagnoses=[Diagnosis("子宫肌瘤", "D25.9", is_primary=True)],
    )
    rec.documents = [
        Document("首次病程记录", created_at=adm + timedelta(hours=5),
                 author=_sig("赵医生", "住院医师", adm + timedelta(hours=5)),
                 text="诊疗计划齐全。"),
        Document("出院记录", created_at=adm + timedelta(days=3, hours=2),
                 author=_sig("赵医生", "住院医师", adm + timedelta(days=3, hours=2)),
                 text="出院诊断：子宫肌瘤。"),
    ]
    # 缺入院记录 -> QC-COMP-001; 连带其字段规则不触发(文书不存在则跳过)
    return LabeledRecord(rec, {"QC-COMP-001"}, "缺少入院记录")


def _late_admission_record() -> LabeledRecord:
    """入院记录超24小时 + 首次病程超8小时。"""
    adm = datetime(2026, 3, 3, 8, 0)
    rec = MedicalRecord(
        record_id="R-DEFECT-002", patient_name="王五", gender="男", age=60,
        admission_time=adm, discharge_time=adm + timedelta(days=2),
        department="呼吸内科",
        diagnoses=[Diagnosis("肺炎", "J18.9", is_primary=True)],
    )
    rec.documents = [
        Document("入院记录", created_at=adm + timedelta(hours=30),  # 超24h
                 author=_sig("钱医生", "住院医师", adm + timedelta(hours=30)),
                 fields={"主诉": "咳嗽发热5天", "现病史": "5天前受凉后...",
                         "既往史": "无特殊", "体格检查": "T38.5℃...", "初步诊断": "肺炎"},
                 text="主诉：咳嗽发热5天。初步诊断：肺炎。"),
        Document("首次病程记录", created_at=adm + timedelta(hours=12),  # 超8h
                 author=_sig("钱医生", "住院医师", adm + timedelta(hours=12)),
                 text="诊疗计划。"),
        Document("出院记录", created_at=adm + timedelta(days=2, hours=2),
                 author=_sig("钱医生", "住院医师", adm + timedelta(days=2, hours=2)),
                 text="出院诊断：肺炎。"),
    ]
    return LabeledRecord(rec, {"QC-TIME-001", "QC-TIME-002"}, "入院记录与首次病程超时")


def build_dataset() -> list[LabeledRecord]:
    """构造完整标注数据集(正样本 + 各类缺陷样本)。"""
    samples: list[LabeledRecord] = [
        LabeledRecord(_perfect_record(), set(), "合规满分病历(负样本)"),
        _missing_admission_record(),
        _late_admission_record(),
    ]
    samples.extend(_extra_defect_samples())
    return samples


# 进一步的缺陷样本在 dataset_extra 中定义(保持文件精简)
from .dataset_extra import _extra_defect_samples  # noqa: E402
