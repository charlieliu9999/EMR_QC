# 中国电子病历质控系统 (EMR-QC)

一个**零外部依赖**（纯 Python 标准库）的电子病历质量控制引擎，依据国家卫健委《病历书写基本规范》《电子病历应用管理规范(试行)》《住院病案首页数据填写质量规范》等标准，对住院病历进行自动化质控。

## 特性

- **零依赖**: 纯标准库实现，无需 pip 安装任何包，适合医院内网离线部署
- **国标覆盖**: 内置 22 条国家级质控规则（完整性/时效性/一致性/规范性/医疗安全）
- **声明式规则**: JSON DSL 描述规则，非开发人员也能扩展
- **可评测**: 自带标注数据集与评测框架（precision/recall/F1）
- **即开即用**: CLI 直接运行质控与评测

## 快速开始

### 运行评测（验证系统）

```bash
python -m emr_qc.cli eval
```

输出整体 precision/recall/F1 及按类别/严重程度细分指标。

### 对演示数据质控

```bash
python -m emr_qc.cli check --demo
```

查看 9 份样本病历的质控报告（含缺陷明细、评分、评级）。

### 列出所有规则

```bash
python -m emr_qc.cli rules -v
```

查看 22 条规则的 ID、类别、严重程度、法规依据。

### 输出到文件

```bash
python -m emr_qc.cli eval -o reports/eval.txt
python -m emr_qc.cli check --demo -f json -o reports/qc_results.json
```

## 项目结构

```
emr_qc/
├── models.py          核心数据模型（病历/文书/诊断/签名/缺陷）
├── rule_base.py       规则基类、上下文、注册表
├── rules_dsl.py       JSON DSL 规则加载器
├── builtin_rules.py   复杂 Python 规则（一致性/安全）
├── engine.py          质控引擎（编排规则执行、评分）
├── report.py          质控报告生成
├── dataset.py         合成标注数据集（9份样本）
├── eval.py            评测框架（precision/recall/F1）
└── cli.py             命令行入口

data/
└── rules/
    └── national_rules.json  国标规则定义（16条 JSON DSL）
```

## 规则体系

### 四大质控维度 + 医疗安全

| 类别     | 规则数 | 示例                                    |
|----------|--------|----------------------------------------|
| 完整性   | 8      | 入院记录必须存在、主诉/现病史/体格检查必填 |
| 时效性   | 3      | 入院记录24h内完成、首次病程8h内完成      |
| 规范性   | 4      | 医师签名、禁止占位符、出院记录须含出院诊断 |
| 一致性   | 4      | 诊断与性别一致、入出院时间逻辑、主诊唯一   |
| 医疗安全 | 3      | 手术知情同意、文书时间顺序                |

### 评分与评级

- **百分制扣分**: 100 - Σ缺陷权重（严重10分、主要5分、一般2分）
- **评级规则**（参考病案评级惯例）:
  - 甲级: 得分 ≥ 90 且无严重缺陷
  - 乙级: 75 ≤ 得分 < 90 或有严重缺陷但 ≥ 75
  - 丙级: 得分 < 75

## 扩展规则

### JSON DSL（适合常见规则）

编辑 `data/rules/national_rules.json` 或创建新 JSON 文件:

```json
{
  "id": "QC-CUSTOM-001",
  "title": "手术记录必须存在",
  "category": "完整性",
  "severity": "严重缺陷",
  "source": "《病历书写基本规范》第二十九条",
  "check": {
    "type": "doc_required",
    "doc_type": "手术记录"
  }
}
```

支持的 check 类型: `record_field_required`, `doc_required`, `doc_field_required`, `signature_required`, `timeliness`, `text_forbidden`, `text_pattern_required`。

### Python 代码（适合复杂逻辑）

在 `builtin_rules.py` 中添加函数规则:

```python
def _my_rule(record, ctx, rule):
    # 自定义逻辑
    if some_condition:
        yield rule.issue(detail="缺陷描述", location="位置")
```

注册到 `build_builtin_rules()`。

## 架构设计

### 设计决策

1. **为什么零依赖**: 医院内网常无外网访问，pip 安装困难；标准库保证兼容性
2. **为什么 JSON 而非 YAML**: 标准库自带 `json`，无需 PyYAML；医疗场景更重稳定性
3. **为什么合成数据**: 真实病历涉及患者隐私需脱敏+伦理审批；合成数据可精确控制缺陷类型用于评测

### 与真实 HIS 对接

当前使用内存数据结构 `MedicalRecord`。真实部署时：

1. **方案 A**: 实现 `load_from_his_db(conn, record_id)` 从 HIS 数据库加载并映射到 `MedicalRecord`
2. **方案 B**: 实现 `load_from_fhir_json(path)` 解析 HL7 FHIR 格式（可接 HAPI FHIR）
3. **方案 C**: 实现 `load_from_cda_xml(path)` 解析 CDA 文档

核心逻辑（规则引擎）与数据加载层解耦。

## 评测结果

在内置 9 份标注数据集上的评测指标（期望值）:

- **Precision**: > 95% （低误报）
- **Recall**: > 90% （低漏检）
- **F1-Score**: > 92%

运行 `python -m emr_qc.cli eval` 验证实际指标。

## 下一步工作

- [ ] 自然语言处理: 中文医疗 NER（提取症状/诊断/用药）辅助质控
- [ ] 知识图谱: 疾病-检查-用药映射，验证临床合理性
- [ ] 地区规则: 省级卫健委实施细则的参数覆盖
- [ ] Web 界面: 质控报表可视化（ECharts）
- [ ] 真实数据集: 与医院合作获取脱敏数据评测

## 法规依据

- 《病历书写基本规范》(卫医政发〔2010〕11号)
- 《电子病历应用管理规范(试行)》(卫医政发〔2017〕14号)
- 《住院病案首页数据填写质量规范(暂行)》(国卫办医发〔2016〕24号)
- 《医疗机构管理条例》第三十三条（知情同意）

## License

MIT License

## 贡献

欢迎提交规则扩展、真实数据评测、HIS/FHIR 对接实现。

---

**注意**: 本系统为技术演示，真实医疗场景部署前需医务人员验证规则准确性，并通过真实数据集评测。
