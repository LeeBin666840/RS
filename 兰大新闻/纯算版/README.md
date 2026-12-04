# 兰州大学新闻：Python 算法 + requests

默认页面：https://news.lzu.edu.cn/info/1052/1195455.htm

当前主入口已使用 Python 生成 RS Cookie。网络全部通过 `requests.Session`；不调用 Node.js、sdenv、浏览器或外部 JavaScript 引擎。`esprima` 只负责把动态代码解析为 AST，配置解码所需的 VMP 算术由本项目的 Python 代码处理，AES 由 PyCryptodome 提供。

## 运行

本机依赖已安装，在 PyCharm 选择上两级根项目的 `.venv`，直接运行本目录 `main.py`。在本目录的 PowerShell 可运行 `..\..\.venv\Scripts\python.exe main.py`。新环境使用 Python 3.10+（本次实测 Python 3.13）：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

控制台会输出：本次Cookie 名称与长度（值已隐藏），不输出 Cookie 值或请求头、HTTP 状态序列、标题和可阅读的正文 text。

```powershell
.\.venv\Scripts\python.exe main.py --output output\another-run --timeout 30
```

`--timeout` 为单次 HTTP 请求的秒数。只适配该域名相同模板的新闻页面，一次校验失败即报告，不无限重试。

## 代码与计算链

- `main.py`：同一 Session 获取 412 页面、下载校验 JS、计算 Cookie、再次请求并提取正文。
- `rs_python/codegen.py`：解析静态表，复现由 nsd 决定的名称排列和动态代码生成，包括 debugger 插入。代码字符串仅用于校验和计算及 AST 解析，不交给 JS 引擎。
- `rs_python/configuration.py`、`vm.py`：用 Python 解码 cd、处理配置解码所需的受限 VMP 指令，得到当次密钥表。
- `rs_python/solver.py`：计算动态代码指纹，组装本站的 TLV 数据，执行压缩、异或、双层 AES-CBC、CRC-32 与自定义 Base64，生成新的 Cookie。
- `rs_python/crypto.py`：Huffman、变长长度、TLV 和 AES-CBC 辅助方法。

使用固定的兼容指纹配置与本站格式常量，不探测真实浏览器环境。时间、随机数、代码指纹、动态密钥均重新计算；没有保存并复用成功 Cookie。当前适配绑定校验脚本 SHA-256，脚本升级时会停止并要求适配，不能视为所有瑞数站点的通用算法。

## 输出与验证

默认输出到 `output/requests`：

- `article.txt`：标题、来源和正文。
- `article.json`：正文、图片链接、时间、状态序列与计算元数据，不含 Cookie 令牌。
- `page.html`：服务端返回的正常 HTML。
- `run.json`：最近运行结果；失败时另存 `failure.html`，保留旧正文但不将其报告为本次成功。
- `verification.json`：禁用子进程情况下的三次新会话验收记录。

```powershell
.\.venv\Scripts\python.exe -m unittest -v test_main.py test_rs_python.py
```

11 项离线测试通过，另在禁止创建子进程的条件下，三个全新会话均为 `412 -> 200`、正文 1082 字符。旧版输出目录中可能留有早先浏览器/Node 版本的历史结果，当前实现不读取它们来完成校验。

## Skill 与来源

[完整 skill](skills/lzu-rs-python/SKILL.md) 包含独立代码副本、Python 计算链与验收步骤；[技术分析](skills/lzu-rs-python/references/investigation.md) 记录了动态参数、序列化和加密细节。

代码生成、部分配置解码及 Huffman 逻辑参考并移植自 [pysunday/rs-reverse 1.16.3](https://github.com/pysunday/rs-reverse)，许可与归属见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。未使用最初无法访问的 Gitee 仓库。

该站点可确认具有瑞数 VMP 特征，官方产品代数未核实，不根据 412 或 Cookie 后缀宣称为第几代。
