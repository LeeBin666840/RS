---
name: lzu-rs-python
description: 使用 Python 算法与 requests 获取 news.lzu.edu.cn 新闻正文，计算本站当前 VMP 校验 Cookie，不依赖 Node.js、sdenv 或浏览器。适用于该站点抓取、复现和排查，不宣称支持其他瑞数站点。
---

# 兰大新闻 Python 校验与抓取

## 目标与实现边界

用全新 `requests.Session` 取得指定新闻的 HTTP 200，并确认标题和正文存在。当前代码已将 Cookie 计算移植为 Python：配置解析、受限 VMP 算术、指纹序列化、压缩及加密均不调用 JS 引擎；AES 使用 PyCryptodome。

不要启动 Node.js、sdenv、浏览器，或读取历史 Cookie 来完成验证。该适配绑定本站当前校验脚本摘要；遇到新版本应报告并重新适配，不自动回退旧方案。

## 独立运行

运行代码在 [scripts](scripts/)，可随整个 skill 复制。Python 3.10+，本次验证为 Python 3.13。不需要 npm 安装。

在 `scripts` 目录执行：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

macOS/Linux 使用 `.venv/bin/python`；跨平台尚未在本任务中实测。

可指定同站新闻与输出目录：

```powershell
.\.venv\Scripts\python.exe main.py "https://news.lzu.edu.cn/info/1052/1195455.htm" --output output\current --timeout 30
```

默认控制台输出Cookie 名称与长度（值已隐藏），不输出 Cookie 值或请求头、标题和正文 text。公开版隐藏所有会话值；不将 Cookie 硬编码或写入文章 JSON。

## 请求与计算步骤

配套源码已逐阶段加中文注释。学习时先看 solver.py 的六段计算链，再跟进 configuration.py 的任务解码及 crypto.py 的字节处理；固定兼容项与尚未确认的字段语义已在注释中区分，不将它们误当成实时浏览器探测。

1. 新 Session 请求文章，保存服务端下发的 Cookie。仅在 202/412 且 HTML 含 `$_ts` 时启动求解。
2. 解析并下载当前同源外部 JS，校验其 SHA-256。不得硬编码当次 nsd、cd、成功 Cookie 或动态密钥。
3. 用 Python 解析静态字符串表，按 nsd 复现名称洗牌和代码生成。保留字符顺序、换行及 debugger 插入，否则动态代码校验值不同。
4. 解析动态代码 AST，用受限 Python 求值器完成配置解码的 VMP 算术，得到 8 字节异或偏移，再解出当次密钥表。
5. 计算代码指纹与当次时间、随机数，按本站兼容指纹配置组装 TLV。Huffman 压缩后异或前 16 字节，执行内层 AES-CBC；封装时间与动态字段，加 CRC-32，再执行带新随机 IV 的外层 AES-CBC，最后自定义 Base64 编码。
6. 将新 Cookie 写回原 Session，携带服务端 Cookie 再次请求。必须同时验证 HTTP 200、标题和正文，才能报告成功。

详细结构、兼容配置与源码对应见 [references/investigation.md](references/investigation.md)。Cookie 入口见 [scripts/rs_python/solver.py](scripts/rs_python/solver.py)，HTTP 入口见 [scripts/main.py](scripts/main.py)。

## 验收与交付

运行离线检查：

```powershell
.\.venv\Scripts\python.exe -m unittest -v test_main.py test_rs_python.py
```

实时验证使用至少两个新会话；服务器直接返回 200 也可接受。记录状态序列、正文长度、时间和 `solver.engine`。检查最近 `run.json`，不能只看旧文章文件是否存在。

确认没有 Node 回退时，可在验收 Python 进程中将 `subprocess.Popen` 替换为抛出异常的函数，再调用 `fetch_article`。该实现没有启动子进程的运行路径。

交付当前代码、运行命令、正文和验证报告。更改算法后同时更新 skill 内代码副本；源码参考和许可证随包保留在 `THIRD_PARTY_NOTICES.md`。

## 排查原则

根据 `run.json`、`failure.html` 和异常信息区分：网络失败、脚本摘要改变、配置解码失败、AES 数据不符、二次请求仍被拒绝、200 但正文模板改变。

不要因为能生成 343 字符 Cookie 就报告通过。不要为让新版本“继续运行”而盲目删除脚本摘要限制；静态字段布局、VMP 资源编号、客户格式常量和兼容指纹都与此版本绑定。

当前版本表述为“瑞数 VMP 校验”；官方产品代数没有核实，不能根据 412、Cookie 后缀或长度猜测第几代。

## 公开版隐私约定

仅输出 Cookie 名称与长度，不输出真实值或完整请求头。会话值只用于本机请求；验证码状态、原始响应和诊断数据不提交。发布的 fixtures 是人工合成样本，不能当作实站成功证据。仅在明确授权范围内运行。
