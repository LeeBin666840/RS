# 请求头对照工具

compare_headers.py 使用独立 Session 比较有限的请求头组合，只检查首访，不计算 Cookie。浏览器头为人工示例，不代表任何个人设备。

需要得到目标授权后手动运行。可通过 NMPA_SCREENSHOT_COOKIE 提供自己的临时会话值；报告仅保存名称与长度，不保存 Cookie 原值。生成 results.json 为本机运行产物，不提交。

原始截图、抓包和历史对照结果不随仓库发布。
