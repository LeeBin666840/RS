---
name: sugh-rs-python
description: 使用 requests 和纯 Python 计算 sugh.szu.edu.cn 深圳大学总医院栏目 624 的瑞数 VMP Cookie，获取正常列表及 text。涵盖配置解码、字段掩码和 AES，不依赖 Node.js、sdenv 或浏览器；仅适配已验证构建。
---

# 深圳大学总医院：纯 Python 瑞数栏目

目标为 `https://sugh.szu.edu.cn/Html/News/Columns/624/Index.html`，医院名称是深圳大学总医院，不是 www.szu.edu.cn 大学首页。

代码、测试与参考夹具在 [scripts](scripts/)，可随整个 skill 独立复制。Python 3.13 已实测，在 scripts 目录执行：

```powershell
python -m pip install -r requirements.txt
python -X utf8 main.py
python -m unittest -v test_main.py test_rs_python.py test_masking.py
```

先读 [references/investigation.md](references/investigation.md)，再看 [solver.py](scripts/rs_python/solver.py)、[configuration.py](scripts/rs_python/configuration.py)、[masking.py](scripts/rs_python/masking.py) 的中文注释。

本站协议约束：

1. 用同一新 Session 保留 O、下载本轮 HTML 对应同源 JS，再求解 P。脚本文本 SHA-256 必须匹配支持构建；不要删除摘要保护或套用别站常量。
2. Coder 必须启用 debugger 插入；省略会改变 cp3 并破坏配置任务。cp3 与 Cookie uid 是不同校验。全局数字表资源 78，配置表 51 项，未知资源明确失败。
3. 当前紧凑 TLV 共 153 字节，标签 7 常量为 0x0E0F，标签 6 前缀为 010001000101，标签 4 末项 length(3)，标签 16 中间标志为 1。UA、平台等使用经过验收的兼容配置；不声称完整硬件探测。
4. 逐字段以 seed+tag+1 掩码，整包以 seed 再掩码，LCG 输出为四字节小端。不要与配置任务区的大端混淆。只有压缩更短时采用 Huffman，标志为 4 或 6。
5. 前 16 字节异或后内层 AES-CBC、封装及 CRC、随机 IV 外层 AES-CBC、自定义 Base64 和前缀 a，最终生成本轮 P。动态密钥和随机数不可复用。
6. requests 再请求原栏目，同时验证 200、正确医院/栏目标题和有效列表记录。控制台按需求输出Cookie 名称与长度（值已隐藏） 和实际 Cookie 头，以及正常列表 text。

18 项离线测试通过；两个禁止 subprocess.Popen/os.system/os.startfile 的新会话实测 412 → 200，20 条、1998 字符。运行时不读取测试夹具、历史 Cookie 或 Node 输出。esprima 只解析 AST，受限任务由 Python 求值器处理，不调用 JS 执行引擎。

输出为 output/requests 下的 list.txt/list.json/page.html/page.txt/page.json/run.json。使用最近 run.json 判断当次结果，可传 --output/--timeout；失败保存 failure.html，历史列表不能代表本次成功。

当前范围仅指定公开栏目，不包含分页、文章详情、登录或挂号。链接可能指向微信公众号，仅输出、不继续访问。瑞数 VMP 特征已确认，官方代数未核实。升级后重新检查构建、生成代码、字段和加密流程，按实际服务端响应验收。

保留 THIRD_PARTY_NOTICES.md。维护源码更新后同步 scripts，打包排除依赖、缓存、运行结果、Cookie 和动态 AES key。

## 公开版隐私约定

仅输出 Cookie 名称与长度，不输出真实值或完整请求头。会话值只用于本机请求；验证码状态、原始响应和诊断数据不提交。发布的 fixtures 是人工合成样本，不能当作实站成功证据。仅在明确授权范围内运行。
