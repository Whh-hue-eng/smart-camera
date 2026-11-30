import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ai_pipeline.guardrails import apply_guardrails

results = json.loads((Path(__file__).resolve().parent / "sample_results.json").read_text(encoding="utf-8"))
# 样本被重命名过，按特征选取而不是硬编码文件名：
# 需要的是"明显偏暗且暗部比例高、已触发过兜底"的那一条。
item = next(
    x for x in results
    if x.get("guardrail_checked") and x["opencv"]["brightness"] < 65.0
)
corrected, changed = apply_guardrails(item["result"], item["opencv"])
print(corrected)
print("changed", changed)
assert changed is True
assert corrected["brightness"] >= 1.08
assert corrected["saturation"] == 1.0
assert "偏暗" in corrected["note"]
assert set(corrected) == {"brightness", "saturation", "note"}
print("guardrail test passed")
