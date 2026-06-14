"""单元测试 —— 验证核心模块正确性。

纯标准库实现，使用 unittest。运行: python -m unittest tests/test_core.py
"""

import unittest
from datetime import datetime, timedelta

from emr_qc.dataset import build_dataset
from emr_qc.engine import QCEngine
from emr_qc.eval import evaluate
from emr_qc.models import (
    Category,
    Diagnosis,
    Document,
    MedicalRecord,
    Severity,
    Signature,
)
from emr_qc.rule_base import RuleContext


class TestModels(unittest.TestCase):
    """测试数据模型。"""

    def test_signature(self):
        sig = Signature(signer="张医生", role="主治医师", signed_at=datetime.now())
        self.assertEqual(sig.signer, "张医生")

    def test_document_has_field(self):
        doc = Document("入院记录", fields={"主诉": "胸痛", "现病史": ""})
        self.assertTrue(doc.has("主诉"))
        self.assertFalse(doc.has("现病史"))  # 空字符串视为缺失
        self.assertFalse(doc.has("体格检查"))

    def test_medical_record_queries(self):
        adm = datetime(2026, 1, 1, 8, 0)
        rec = MedicalRecord("R001", admission_time=adm, discharge_time=adm + timedelta(days=3))
        rec.documents = [
            Document("入院记录", created_at=adm + timedelta(hours=2)),
            Document("首次病程记录", created_at=adm + timedelta(hours=5)),
        ]
        self.assertTrue(rec.has_doc("入院记录"))
        self.assertFalse(rec.has_doc("出院记录"))
        self.assertEqual(len(rec.docs_of("入院记录")), 1)
        self.assertEqual(rec.length_of_stay_hours, 72.0)


class TestEngine(unittest.TestCase):
    """测试质控引擎。"""

    def test_perfect_record(self):
        """合规病历得分应为100，甲级。"""
        adm = datetime(2026, 2, 1, 9, 0)
        rec = MedicalRecord("R-PERFECT", admission_time=adm, discharge_time=adm + timedelta(days=2))
        rec.documents = [
            Document(
                "入院记录", created_at=adm + timedelta(hours=2),
                author=Signature(signer="李医生", signed_at=adm + timedelta(hours=2)),
                fields={"主诉": "发热", "现病史": "发热3天", "既往史": "无", "体格检查": "T38℃", "初步诊断": "感冒"},
                text="主诉：发热。初步诊断：感冒。"
            ),
            Document(
                "首次病程记录", created_at=adm + timedelta(hours=6),
                author=Signature(signer="李医生", signed_at=adm + timedelta(hours=6)),
            ),
            Document(
                "出院记录", created_at=adm + timedelta(days=2, hours=2),
                author=Signature(signer="李医生", signed_at=adm + timedelta(days=2, hours=2)),
                text="出院诊断：感冒。"
            ),
        ]
        rec.diagnoses = [Diagnosis("感冒", "J00", is_primary=True)]

        engine = QCEngine.with_default_rules()
        result = engine.check(rec)
        self.assertEqual(len(result.issues), 0, f"合规病历不应有缺陷，实际: {[i.rule_id for i in result.issues]}")
        self.assertEqual(result.score, 100.0)
        self.assertEqual(result.grade, "甲")

    def test_missing_admission_record(self):
        """缺入院记录应触发 QC-COMP-001。"""
        adm = datetime(2026, 2, 2, 10, 0)
        rec = MedicalRecord("R-DEFECT", admission_time=adm)
        rec.documents = [
            Document("首次病程记录", created_at=adm + timedelta(hours=5),
                     author=Signature(signer="王医生", signed_at=adm + timedelta(hours=5)))
        ]

        engine = QCEngine.with_default_rules()
        result = engine.check(rec)
        rule_ids = {i.rule_id for i in result.issues}
        self.assertIn("QC-COMP-001", rule_ids)
        self.assertLess(result.score, 100.0)

    def test_late_admission_record(self):
        """入院记录超24h应触发 QC-TIME-001。"""
        adm = datetime(2026, 2, 3, 8, 0)
        rec = MedicalRecord("R-LATE", admission_time=adm, discharge_time=adm + timedelta(days=1))
        rec.documents = [
            Document(
                "入院记录", created_at=adm + timedelta(hours=30),  # 超时
                author=Signature(signer="赵医生", signed_at=adm + timedelta(hours=30)),
                fields={"主诉": "头痛", "现病史": "...", "既往史": "无", "体格检查": "正常", "初步诊断": "偏头痛"},
            ),
            Document("首次病程记录", created_at=adm + timedelta(hours=7),
                     author=Signature(signer="赵医生", signed_at=adm + timedelta(hours=7))),
            Document("出院记录", created_at=adm + timedelta(days=1, hours=2),
                     author=Signature(signer="赵医生", signed_at=adm + timedelta(days=1, hours=2)),
                     text="出院诊断：偏头痛。"),
        ]
        rec.diagnoses = [Diagnosis("偏头痛", is_primary=True)]

        engine = QCEngine.with_default_rules()
        result = engine.check(rec)
        rule_ids = {i.rule_id for i in result.issues}
        self.assertIn("QC-TIME-001", rule_ids)


class TestEvaluation(unittest.TestCase):
    """测试评测框架。"""

    def test_eval_on_dataset(self):
        """在内置数据集上评测，验证指标计算正确。"""
        engine = QCEngine.with_default_rules()
        dataset = build_dataset()
        report = evaluate(engine, dataset)

        self.assertEqual(report.samples_count, len(dataset))
        self.assertGreater(report.overall.tp, 0, "应有正确检出(TP)")
        # 允许少量误报/漏检（数据集与规则协同设计）
        self.assertGreaterEqual(report.overall.precision, 0.80, "Precision应 >= 80%")
        self.assertGreaterEqual(report.overall.recall, 0.80, "Recall应 >= 80%")
        self.assertGreaterEqual(report.overall.f1, 0.80, "F1应 >= 80%")


if __name__ == "__main__":
    unittest.main()
