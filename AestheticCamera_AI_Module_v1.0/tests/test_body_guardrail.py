import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from ai_pipeline.guardrails import apply_guardrails
features = {
    'brightness': 76.44,
    'shadow_ratio': 0.3907,
    'highlight_ratio': 0.0064,
    'saturation': 0.4099,
    'body': {'brightness': 34.67, 'shadow_ratio': 0.6674},
}
result, changed = apply_guardrails(
    {'brightness': 1.0, 'saturation': 1.0, 'note': '当前构图较为协调'},
    features,
)
print(result)
print('changed', changed)
assert changed
assert result['brightness'] >= 1.12
assert result['note'] == '主体偏暗，适当提亮'
print('body guardrail test passed')
