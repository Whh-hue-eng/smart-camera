# 测试说明

## 正式测试

```powershell
python tests\test_contract.py
python tests\benchmark.py path\to\photo.jpg --runs 5
python tests\test_guardrails.py
python tests\test_body_guardrail.py
```

## 接口合同测试

`test_contract.py` 检查：

- 输出只有 brightness、saturation、note
- brightness 和 saturation 是 float
- note 是 str
- 数值范围正确
- note 不超过20个汉字
- JSON 可以安全序列化

## 性能测试

`benchmark.py` 会记录每张图片的耗时、最小耗时、中位耗时和最大耗时。

## 样例结果

`sample_results.json` 保存了当前七张样例的检测结果、OpenCV 指标、模型输出和耗时。

## 测试图片

测试图片不随交付包发送。请把 JPG/JPEG 图片放到 `samples/`，或使用自己的图片路径运行。
