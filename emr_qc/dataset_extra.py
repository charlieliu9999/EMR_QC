"""额外的缺陷样本 —— 覆盖完整性/签名/规范性/一致性/安全规则。"""

from datetime import datetime, timedelta

from .dataset import LabeledRecord, _sig
from .models import Diagnosis, Document, MedicalRecord, Signature


def _missing_fields() -> LabeledRecord:
    """入院记录字段缺失(主诉/现病史/初步诊断)。"""
    adm = datetime(2026, 3, 4, 10, 0)
    rec = MedicalRecord(
        record_id="R-DEFECT-003", patient_name="刘六", gender="女", age=28,
        admission_time=adm, discharge_time=adm + timedelta(days=1),
        department="妇科",
        diagnoses=[Diagnosis("阑尾炎", "K35.8", is_primary=True)],
    )
    rec.documents = [
        Document("入院记录", created_at=adm + timedelta(hours=3),
                 author=_sig("周医生", "住院医师", adm + timedelta(hours=3)),
                 fields={"既往史": "无特殊", "体格检查": "腹部压痛..."},  # 缺主诉/现病史/初步诊断
                 text="体格检查：腹部压痛。"),
        Document("首次病程记录", created_at=adm + timedelta(hours=5),
                 author=_sig("周医生", "住院医师", adm + timedelta(hours=5)),
                 text="诊疗计划。"),
        Document("出院记录", created_at=adm + timedelta(days=1, hours=2),
                 author=_sig("周医生", "住院医师", adm + timedelta(days=1, hours=2)),
                 text="出院诊断：阑尾炎。"),
    ]
    return LabeledRecord(rec, {"QC-COMP-010", "QC-COMP-011", "QC-COMP-014"},
                         "入院记录缺主诉/现病史/初步诊断")


def _missing_signatures() -> LabeledRecord:
    """入院记录与首次病程缺医师签名。"""
    adm = datetime(2026, 3, 5, 11, 0)
    rec = MedicalRecord(
        record_id="R-DEFECT-004", patient_name="陈七", gender="男", age=50,
        admission_time=adm, discharge_time=adm + timedelta(days=2),
        department="神经内科",
        diagnoses=[Diagnosis("脑梗死", "I63.9", is_primary=True)],
    )
    rec.documents = [
        Document("入院记录", created_at=adm + timedelta(hours=4),
                 author=None,  # 缺签名
                 fields={"主诉": "右侧肢体无力2天", "现病史": "2天前突发...",
                         "既往史": "高血压", "体格检查": "右侧肌力3级", "初步诊断": "脑梗死"},
                 text="主诉：右侧肢体无力2天。初步诊断：脑梗死。"),
        Document("首次病程记录", created_at=adm + timedelta(hours=6),
                 author=Signature(),  # 签名存在但 signer 为 None
                 text="病情分析。"),
        Document("出院记录", created_at=adm + timedelta(days=2, hours=3),
                 author=_sig("吴医生", "住院医师", adm + timedelta(days=2, hours=3)),
                 text="出院诊断：脑梗死。"),
    ]
    return LabeledRecord(rec, {"QC-SIGN-001", "QC-SIGN-002"}, "入院记录与首次病程缺医师签名")


def _text_defects() -> LabeledRecord:
    """病历文本含占位符。"""
    adm = datetime(2026, 3, 6, 9, 0)
    rec = MedicalRecord(
        record_id="R-DEFECT-005", patient_name="郑八", gender="男", age=35,
        admission_time=adm, discharge_time=adm + timedelta(days=1),
        department="骨科",
        diagnoses=[Diagnosis("胫骨骨折", "S82.2", is_primary=True)],
    )
    rec.documents = [
        Document("入院记录", created_at=adm + timedelta(hours=2),
                 author=_sig("孙医生", "住院医师", adm + timedelta(hours=2)),
                 fields={"主诉": "右小腿外伤1天", "现病史": "外伤史...", "既往史": "无",
                         "体格检查": "右胫骨局部肿胀...", "初步诊断": "胫骨骨折"},
                 text="主诉：右小腿外伤1天。XXX待补充。初步诊断：胫骨骨折。"),  # 含占位符
        Document("首次病程记录", created_at=adm + timedelta(hours=5),
                 author=_sig("孙医生", "住院医师", adm + timedelta(hours=5)),
                 text="诊疗计划。"),
        Document("出院记录", created_at=adm + timedelta(days=1, hours=2),
                 author=_sig("孙医生", "住院医师", adm + timedelta(days=1, hours=2)),
                 text="病情好转。"),  # 缺"出院诊断"
    ]
    return LabeledRecord(rec, {"QC-NORM-001", "QC-NORM-002"}, "入院记录含占位符、出院记录缺出院诊断")


def _gender_inconsistency() -> LabeledRecord:
    """性别与诊断矛盾(男性出现妊娠)。"""
    adm = datetime(2026, 3, 7, 8, 30)
    rec = MedicalRecord(
        record_id="R-DEFECT-006", patient_name="赵九", gender="男", age=32,  # 男性
        admission_time=adm, discharge_time=adm + timedelta(days=1),
        department="内科",
        diagnoses=[
            Diagnosis("妊娠合并高血压", "O10.9", is_primary=True),  # 女性专属诊断
            Diagnosis("高血压病", "I10"),
        ],
    )
    rec.documents = [
        Document("入院记录", created_at=adm + timedelta(hours=3),
                 author=_sig("冯医生", "住院医师", adm + timedelta(hours=3)),
                 fields={"主诉": "血压升高", "现病史": "...", "既往史": "无",
                         "体格检查": "BP150/95", "初步诊断": "妊娠合并高血压"},
                 text="主诉：血压升高。初步诊断：妊娠合并高血压。"),
        Document("首次病程记录", created_at=adm + timedelta(hours=6),
                 author=_sig("冯医生", "住院医师", adm + timedelta(hours=6)),
                 text="诊疗计划。"),
        Document("出院记录", created_at=adm + timedelta(days=1, hours=2),
                 author=_sig("冯医生", "住院医师", adm + timedelta(days=1, hours=2)),
                 text="出院诊断：妊娠合并高血压。"),
    ]
    return LabeledRecord(rec, {"QC-CONS-001"}, "男性患者出现妊娠诊断(性别一致性)")


def _admission_discharge_time_error() -> LabeledRecord:
    """出院时间早于入院时间。"""
    adm = datetime(2026, 3, 8, 14, 0)
    dis = datetime(2026, 3, 7, 10, 0)  # 出院早于入院
    rec = MedicalRecord(
        record_id="R-DEFECT-007", patient_name="何十", gender="女", age=40,
        admission_time=adm, discharge_time=dis,
        department="内科",
        diagnoses=[Diagnosis("感冒", "J00", is_primary=True)],
    )
    rec.documents = [
        Document("入院记录", created_at=adm + timedelta(hours=2),
                 author=_sig("蒋医生", "住院医师", adm + timedelta(hours=2)),
                 fields={"主诉": "发热咳嗽", "现病史": "...", "既往史": "无",
                         "体格检查": "T37.8℃", "初步诊断": "感冒"},
                 text="主诉：发热咳嗽。初步诊断：感冒。"),
        Document("首次病程记录", created_at=adm + timedelta(hours=5),
                 author=_sig("蒋医生", "住院医师", adm + timedelta(hours=5)),
                 text="诊疗计划。"),
        Document("出院记录", created_at=dis + timedelta(hours=2),  # 出院记录时间也异常
                 author=_sig("蒋医生", "住院医师", dis + timedelta(hours=2)),
                 text="出院诊断：感冒。"),
    ]
    return LabeledRecord(rec, {"QC-CONS-003", "QC-CONS-004"}, "出院时间早于入院时间")


def _surgery_no_consent() -> LabeledRecord:
    """有手术记录但缺手术同意书。"""
    adm = datetime(2026, 3, 9, 9, 0)
    rec = MedicalRecord(
        record_id="R-DEFECT-008", patient_name="宋十一", gender="男", age=55,
        admission_time=adm, discharge_time=adm + timedelta(days=5),
        department="普外科",
        diagnoses=[Diagnosis("胆囊炎", "K81.9", is_primary=True)],
    )
    rec.documents = [
        Document("入院记录", created_at=adm + timedelta(hours=2),
                 author=_sig("韩医生", "住院医师", adm + timedelta(hours=2)),
                 fields={"主诉": "右上腹痛3天", "现病史": "3天前进食油腻后...",
                         "既往史": "无", "体格检查": "右上腹压痛", "初步诊断": "胆囊炎"},
                 text="主诉：右上腹痛3天。初步诊断：胆囊炎。"),
        Document("首次病程记录", created_at=adm + timedelta(hours=5),
                 author=_sig("韩医生", "住院医师", adm + timedelta(hours=5)),
                 text="诊疗计划：择期手术。"),
        Document("手术记录", created_at=adm + timedelta(days=1, hours=10),  # 有手术
                 author=None,  # 缺术者签名
                 fields={"手术名称": "腹腔镜胆囊切除术", "术者": "杨医生"},
                 text="手术名称：腹腔镜胆囊切除术。手术顺利。"),
        # 缺手术同意书
        Document("出院记录", created_at=adm + timedelta(days=5, hours=2),
                 author=_sig("韩医生", "住院医师", adm + timedelta(days=5, hours=2)),
                 text="出院诊断：胆囊炎。术后恢复良好。"),
    ]
    return LabeledRecord(rec, {"QC-SAFE-001", "QC-SIGN-003"}, "有手术但缺同意书，且手术记录缺术者签名")


def _extra_defect_samples() -> list[LabeledRecord]:
    """返回补充的缺陷样本集。"""
    return [
        _missing_fields(),
        _missing_signatures(),
        _text_defects(),
        _gender_inconsistency(),
        _admission_discharge_time_error(),
        _surgery_no_consent(),
    ]
