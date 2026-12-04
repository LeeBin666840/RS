---
name: lzu-rs-node-env
description: 使用 requests 与本地 Node.js、sdenv 补环境获取 news.lzu.edu.cn 新闻正文，适用于需要保留或研究补环境实现的任务。运行原站校验 JS，不启动浏览器；需要纯 Python 算法时使用对应 Python 版本。
---

# 兰大新闻 Node.js 补环境版

## 范围

使用同一 requests Session 获取校验页和外部脚本，在本地 Node.js 的 sdenv 环境执行原站 JS，返回 Cookie 后再次请求新闻。不要启动浏览器、读取历史浏览器 Cookie，或悄悄切换旁边的 Python 算法实现。

此 skill 与 Python 算法版分别保留，用于对照学习。它负责环境仿真，不宣称完成加密算法还原，也不代表可通过所有瑞数站点。

## 独立运行

代码在 [scripts](scripts/) 中，Python 3.10+、Node.js 24；本次使用 Python 3.13、Node.js 24.3.0。在 scripts 目录执行：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm.cmd ci --ignore-scripts
.\.venv\Scripts\python.exe main.py
```

macOS/Linux 使用 `npm` 和 `.venv/bin/python`；跨平台运行未在本任务中实测。保留包锁和 `.npmrc`，不去掉 `--ignore-scripts` 或 Node 的 `--allow-natives-syntax`。

## 执行步骤

配套 main.py 与 rs_cookie.cjs 已加中文注释，按数据流阅读：Session -> 输入 JSON -> CookieJar/环境 -> 原站 JS -> 返回 JSON -> 二次请求。注意 750ms 是取值时机，不是服务端校验通过的证据。

1. 建立新 Session 请求用户指定的同站新闻，保存响应 Cookie，检查 202/412 与 `$_ts` 标识。
2. 解析本次 HTML 的同源脚本 src，全部由 requests 下载。不要固定动态参数、入口函数名、成功 Cookie 或脚本文件名。
3. 将 HTML、JS、URL、UA、Cookie 属性通过 stdin JSON 传给 `rs_cookie.cjs`。不把令牌放进子进程命令行参数。
4. sdenv 创建 DOM 环境；CookieJar 保留 HttpOnly、Secure、Domain、Path。document.all 的 native 辅助模块通过 V8 undetectable 对象替代，Canvas 使用预编译后端。
5. 离线 ResourceLoader 只供应 Python 下载的脚本，未映射资源没有网络回退。按 HTML 解析顺序执行原站 JS，而非先解析完整 DOM 再手动执行脚本。
6. 取回当次生成的 Cookie，回填原 Session，打印完整 RS 值与实际 Cookie 请求头，再请求文章。
7. 只有响应为 200 且 h1 与正文节点存在非空文本才报告成功。控制台输出标题、正文 text，输出目录保存文章与 run.json。

对应代码：[scripts/main.py](scripts/main.py)、[scripts/rs_cookie.cjs](scripts/rs_cookie.cjs)。需要排查环境和生命周期时阅读 [references/investigation.md](references/investigation.md)。

## 验证

执行 `python -m unittest -v test_main.py`。另外以全新会话实时验证，不因 Cookie 长度正确而跳过服务端检查。可以与 Python 算法版本比较去除空白后的正文，不能要求随机 Cookie 相等。

查看最近 run.json 的 success、状态序列和 cookie_engine。失败时保存 failure.html 并停止，不无限重试，也不读取旧正文冒充本次结果。

## 维护边界

Node 的 V8 内部接口、依赖内部路径和校验环境都可能变化。先保留当前版本，复制出新适配后再验证，不覆盖供用户对照的另一个实现。框架的部分 API 为兼容桩，不代表完整浏览器或真实 GPU。

若缺 Node/依赖，修复当前版本的环境；若站点变化，记录新现象再适配。版本仅描述为瑞数 VMP，官方产品代数没有核实。来源和许可见 [scripts/THIRD_PARTY_NOTICES.md](scripts/THIRD_PARTY_NOTICES.md)。

## 公开版隐私约定

仅输出 Cookie 名称与长度，不输出真实值或完整请求头。会话值只用于本机请求；验证码状态、原始响应和诊断数据不提交。发布的 fixtures 是人工合成样本，不能当作实站成功证据。仅在明确授权范围内运行。
