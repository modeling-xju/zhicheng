# -*- coding: utf-8 -*-
"""金凤鸣 after 提示词自动扫描：他项目/demo/PII/占位/字面换行/签名。"""
import re
from pathlib import Path

base = Path("docs/acceptance/jinfengming/after/prompts")
bad = {
    "other_project": r"ZC-260[1-7]|拾光|星野|校园二手|实验室设备预约|跳蚤|二手书",
    "demo_ecom": r"拼团|秒杀|购物车|下单|订单支付|商品发布|库存扣减|评价中心|外卖|机票|酒店",
    "source_pii": r"金凤鸣|20232501063|卢鑫培",
    "placeholder_curly": r"\{[A-Za-z_\u4e00-\u9fa5][^{}\n]{0,20}\}",
    "literal_backslash_n": r"\\n",
    "student_signature": r"学生签名|指导教师意见|年\s+月\s+日",
}
for p in sorted(base.glob("*.md")):
    t = p.read_text(encoding="utf-8")
    hits = {k: len(re.findall(v, t)) for k, v in bad.items()}
    print(p.name, len(t), {k: v for k, v in hits.items() if v})
print("--- masked PII samples")
for p in sorted(base.glob("*.md")):
    t = p.read_text(encoding="utf-8")
    m = re.findall(r"金\*\*|卢\*\*|20\*\*\*63|学号[：:]\s*\S{0,12}", t)
    if m:
        print(p.name, m[:8])
print("--- literal \\n context")
for p in sorted(base.glob("*.md")):
    t = p.read_text(encoding="utf-8")
    for m in re.finditer(r"\\n", t):
        print(p.name, repr(t[max(0, m.start() - 40):m.start() + 40]))
