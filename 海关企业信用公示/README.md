# 海关企业信用公示：纯 Python 与补环境两个版本

目标为 `https://credit.customs.gov.cn/ccppwebserver/pages/ccpp/html/ccppindex.html`。本目录独立保存两份实现；兰大和药监局版本继续保留。

| 版本 | HTTP 请求 | Cookie 计算 | 运行入口 | 独立 skill |
| --- | --- | --- | --- | --- |
| Python 算法版 | requests | Python 配置求值、紧凑 TLV、两层 LCG 掩码、可选 Huffman、AES | [main.py](纯算版/main.py) | [SKILL.md](纯算版/skills/customs-credit-rs-python/SKILL.md) |
| 补环境版 | requests | 本目录 Node.js + sdenv 执行原站 JS | [main.py](补环境版/main.py) | [SKILL.md](补环境版/skills/customs-credit-rs-node-env/SKILL.md) |

两版都不启动浏览器。Python 运行时不使用 Node.js、sdenv 或 JS 执行引擎：esprima 是 Python AST 解析器，配置任务由 Python 求值器处理，AES 使用 PyCryptodome。开发时曾用 Node 参考结果验证字段及掩码，最终 Python 路径独立运行。补环境版的代码、锁文件和安装依赖都在自己的目录，不再引用药监局版本。

## 运行

从项目根目录使用已有虚拟环境：

```powershell
.\.venv\Scripts\python.exe -X utf8 海关企业信用公示\纯算版\main.py
.\.venv\Scripts\python.exe -X utf8 海关企业信用公示\补环境版\main.py
```

也可以在各版目录执行 `python -X utf8 main.py --output output/current --timeout 30`。旧入口 `inspect_site.py` 保留为本地补环境版的兼容入口。

控制台输出本次完整的 `CKvDhNH2GZibP`、Cookie 名称与长度（值已隐藏）及正常首页 text。服务端下发的 `CKvDhNH2GZibO` 保存在同一 Session。文件各写入各自的 `output/requests`：

- `first-response.html`：本轮首访响应。
- `page.html` / `page.txt` / `page.json`：通过后的 HTML、纯文本与元数据。
- `run.json`：最近一次是否成功、状态序列、引擎和时间；失败时另写 `failure.html`，不把旧页面作为成功结果。

全新环境安装：

```powershell
python -m pip install -r 海关企业信用公示\纯算版\requirements.txt
python -m pip install -r 海关企业信用公示\补环境版\requirements.txt
Set-Location 海关企业信用公示\补环境版
npm.cmd ci --ignore-scripts
```

本机实测 Python 3.13、Node 24.3.0；Node 范围为 >=24.3.0 <25，保留 package-lock.json、.npmrc 和 `--allow-natives-syntax`。

## 阅读顺序

先看 [ADAPTATION.md](ADAPTATION.md) 的字段/掩码对照，再看这些带中文注释的核心源码：

1. [solver.py](纯算版/rs_python/solver.py)：从当前挑战到 P Cookie 的完整计算链。
2. [masking.py](纯算版/rs_python/masking.py)：本次新增的两层 LCG 掩码、小端字节序和逆向解包。
3. [configuration.py](纯算版/rs_python/configuration.py)：代码生成、配置任务、50 项动态配置、科学计数法和资源映射。
4. [crypto.py](纯算版/rs_python/crypto.py)：Huffman、变长长度、PKCS#7 和 AES-CBC；[vm.py](纯算版/rs_python/vm.py) 是受限配置求值器。
5. [rs_cookie.cjs](补环境版/rs_cookie.cjs)：CookieJar、document.all、Canvas、离线 ResourceLoader 和执行时序。

两份 skill 都包含可单独分发的 scripts、对应测试、参考说明和第三方许可证，ZIP 分别在各自 `dist` 中。运行 `python 海关企业信用公示/sync_skills.py` 可同步维护源码并重新打包。

## 验证

2026-12-03 的 `新会话验收记录`（运行时本机生成，未随仓库发布）：每版各两轮，四轮都为 **412 → 200**，得到相同标题与 196 字符首页 text；四枚 Cookie 均不同。Python 两轮禁止 `subprocess.Popen`、`os.system`、`os.startfile` 后仍通过。每轮 P Cookie 为 343 字符；长度本身不是通过依据。

```powershell
# 在 纯算版 目录：18 项离线测试
python -m unittest -v test_main.py test_rs_python.py test_masking.py
# 在 补环境版 目录：6 项离线测试，另检查 JS 语法
python -m unittest -v test_main.py
node --check rs_cookie.cjs
# 项目根目录：手动重新联网验收四个新会话
.\.venv\Scripts\python.exe -X utf8 海关企业信用公示\verify_live.py
```

测试夹具是人工合成的掩码测试数据，供离线验证字节序、字段长度及 CRC 位置；不含成功 Cookie 或 AES 密钥，实际运行不读取夹具。

## 企业查询（新增纯 Python）

详细步骤、AI 验证码回调和密码分析见 [企业查询说明.md](企业查询说明.md)。入口为 [query.py](纯算版/query.py)，客户端为 [query_client.py](纯算版/query_client.py)，响应解密为 [business_crypto.py](纯算版/business_crypto.py)。

```powershell
.\.venv\Scripts\python.exe -X utf8 "海关企业信用公示\纯算版\query.py" prepare
.\.venv\Scripts\python.exe -X utf8 "海关企业信用公示\纯算版\query.py" query --state "海关企业信用公示\纯算版\output\query\session.json" --keyword "你的企业名称" --captcha-code "识别结果"
```

先前实测取得并解密 HTTP 200 的 `502：请输入正确的验证码`；后续封装版本复测查询 POST 被 HTTP 400 访问限制页拦截，已停止在线重试。尚未验证有效验证码后的企业数据成功结果。按你的要求，图片识别交给已有 AI 项目；本项目仅下载原图、保留同一会话、接收识别结果。分页名录和详情接口未实现。

纯算版完整离线检查现在为 38 项，增加 `test_business_crypto.py test_query_client.py`。补环境版仍保持首页能力。

正常首页仍可能包含 `$_ts`，因此首页成功条件是 HTTP 200、正确标题与业务搜索控件同时成立。Python 适配绑定当前 JS 摘要，脚本更新会明确停止；具体瑞数产品代数没有核实。
