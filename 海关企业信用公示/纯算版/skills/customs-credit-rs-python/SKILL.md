---
name: customs-credit-rs-python
description: 用 requests 与纯 Python 处理 credit.customs.gov.cn 信用公示首页的 RS Cookie、企业查询请求和业务响应解密，下载验证码并保留会话供外部 AI 项目接入。不依赖 Node.js、sdenv 或浏览器；不内置验证码识别。
---

# 海关企业信用首页：Python 算法

目标为 `https://credit.customs.gov.cn/ccppwebserver/pages/ccpp/html/ccppindex.html`。首页验收要求 HTTP 200、正确标题和业务搜索控件；企业查询另外校验解密后的布尔 ok 字段。有效验证码后的企业数据成功结果尚未验证。

## 独立运行

代码、测试和夹具在 [scripts](scripts/)，可随整个 skill 复制，不依赖原项目。Python 3.13 已实测，在 scripts 目录执行：

```powershell
python -m pip install -r requirements.txt
python -X utf8 main.py
python -m unittest -v test_main.py test_rs_python.py test_masking.py test_business_crypto.py test_query_client.py
```

控制台按用户需求输出本轮Cookie 名称与长度（值已隐藏），不输出 Cookie 值或请求头和正常首页 text。文件为 output/requests 下的 page.html/page.txt/page.json/run.json。用最近 run.json 判断本次结果，不能以旧页面文件冒充成功；可通过 --output/--timeout 调整目录及单次请求超时。

## 必须保留的协议区别

先读 [references/investigation.md](references/investigation.md)，再看 [solver.py](scripts/rs_python/solver.py)、[masking.py](scripts/rs_python/masking.py) 和 [configuration.py](scripts/rs_python/configuration.py) 的中文注释。

1. 首访保留服务端 O Cookie，下载当前同源脚本；本轮 HTML/JS 必须配对，检查已支持的 SHA-256。只在 202/412 且含 $_ts 时求解，正常首页也可能含 $_ts。
2. Python 复现代码生成。当前构建未启用额外 debugger；cp2 数字池支持科学计数法，配置共 50 项；资源 76 是数字表，21/59 是 abs。esprima 仅解析，受限 Python 求值器执行配置任务，不调用 JS 引擎。
3. 计算动态代码 uid，组装当前长度总计 153 字节的紧凑 TLV。标签 7 常量是 0x1110，不能沿用旧站常量；固定兼容指纹与动态字段在源码中明确区分。
4. 用配置槽 47 作为动态掩码种子：每个字段先以 seed+tag+1 掩码，整包再以 seed 掩码。LCG 输出按四字节小端消费；不要与 cp3 任务区的大端掩码混淆。
5. 仅在 Huffman 更短时使用。标志为 4（不压缩）或 6（压缩）；之后 XOR 前 16 字节、内层 AES-CBC、封装和 CRC、外层随机 IV AES-CBC、自定义 Base64 加前缀 a。
6. 名称从当前配置取前缀加 P，放回同一 Session，携带服务端 O 再请求；同时验收状态码、标题和搜索控件。

UA/平台/尺寸/能力位等采用经过验收的兼容配置，不声明完整还原真实硬件探测。具体产品代数未核实。

## 企业查询和外部验证码项目

需要调用查询时读 [references/企业查询说明.md](references/企业查询说明.md)，该文档的协议、密码和状态约定适用于本 skill；项目根目录命令在独立 skill 中改为 scripts 目录下执行：

```powershell
python -X utf8 query.py prepare
python -X utf8 query.py query --state output/query/session.json --keyword "你的企业名称" --captcha-code "识别结果"
```

程序接口是 [query_client.py](scripts/query_client.py) 的 `CustomsClient.query_with_solver(keyword, solver)`：回调接收原图 bytes，返回 str。本 skill 不调用外部 AI 服务。保存/恢复 JSESSIONID、O/P Cookie 和业务密码配置；识别后不能重新取图。图片实际魔数优先于 Content-Type，当前返回 GIF。

接口遇到二次 412 时仍以首页作为 page_url，保存同一会话再重发一次。接口配置槽 22 可能为空，对应 tag 6 的前 8 字节为零；首页有值时仍执行原 AES 解码。业务响应用 [business_crypto.py](scripts/business_crypto.py) 的本站 SM4 变体，不能根据 loadAESDecryptStr 的函数名选择 AES，也不能忽略有符号右移或数据轮字节交换。

此前一次实测到达 HTTP 200、解密出 502 验证码错误。后续封装版复测查询返回 HTTP 400 访问限制页；当前不能报告企业查询全部跑通。遇到明确访问限制保留响应并停止，不自动循环重试。有效验证码查询、分页和详情须分别验收。

## 验收和升级

本次共 38 项离线测试通过。此前首页两个禁止 subprocess.Popen/os.system/os.startfile 的新会话均 412 → 200，生成新的 343 字符 P Cookie；新增查询在线测试与首页结果分开判断。运行时不读取夹具、历史 Cookie 或 Node 输出；`restore_state` 仅在调用方明确指定时恢复刚准备的验证码会话。

再次验收使用新 Session，记录实际状态、标题、引擎和 Cookie 计算元数据。直接 200 时可以报告访问成功，但不能声称本轮覆盖了挑战求解。失败按 run.json/failure.html 区分网络、构建变化、配置资源、掩码/字段布局及二次拒绝；不能仅凭长度正确宣称通过。

脚本变化后重新确认 debugger、资源、字段、掩码和封装，不删除摘要保护来强行运行。维护源码变更后同步本 skill 的 scripts，保留 THIRD_PARTY_NOTICES.md，导出时排除依赖、缓存和运行输出。

## 公开版隐私约定

仅输出 Cookie 名称与长度，不输出真实值或完整请求头。会话值只用于本机请求；验证码状态、原始响应和诊断数据不提交。发布的 fixtures 是人工合成样本，不能当作实站成功证据。仅在明确授权范围内运行。
