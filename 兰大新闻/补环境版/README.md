# 兰大新闻：Node.js 补环境版（恢复）

这是根据本次聊天中此前的实现恢复的版本，保留控制台 RS Cookie 和正文 text 输出。顶层 npm 依赖沿用原版本固定值，`package-lock.json` 重新生成并实测。

HTTP 全部由 Python `requests.Session` 完成；下载的校验 JavaScript 在 Node.js + sdenv 的 DOM 仿真环境中运行。不启动桌面或无头浏览器。本版本不调用旁边的 Python 算法实现。

## 当前项目运行

在本文件所在目录打开 PowerShell，复用项目根目录已有的 Python 虚拟环境：

```powershell
npm.cmd ci --ignore-scripts
..\..\.venv\Scripts\python.exe main.py
```

本次已安装 npm 依赖，无需重复安装即可运行；Node.js 使用 24，实测 24.3.0。PyCharm 中选择根项目的 `.venv` 解释器，运行本目录的 `main.py` 也可以。

若将本目录单独复制到其他地方，在该目录创建独立环境：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm.cmd ci --ignore-scripts
.\.venv\Scripts\python.exe main.py
```

保留 `.npmrc` 和 `--ignore-scripts`，跳过 sdenv 默认的 C++ 编译。本地桥接用 V8 的 `%GetUndetectable()` 提供 document.all 特殊对象，用 `@napi-rs/canvas` 提供 Canvas 后端，所以 Node 启动参数中包含 `--allow-natives-syntax`。

## 学习顺序

1. `main.py` 的 `fetch_article`：首次请求 412、保存 O Cookie、计算并回填 P Cookie、二次请求和正文验收。
2. `main.py` 的 `calculate_cookies`：同源 JS 下载、Python/Node 间 stdin/stdout JSON 传递、CookieJar 属性保留。
3. `rs_cookie.cjs`：sdenv 初始化、document.all 与 Canvas 兼容、离线 ResourceLoader、按 HTML 解析顺序执行原站脚本。

核心区别：本版执行原站 JavaScript 来得到结果；Python 算法版在 `../纯算版/rs_python` 中重建配置与加密计算链。本版不提供动态密钥与所有混淆指令的纯算法还原。

## 输出和检查

结果独立保存于本目录 `output/requests`：`article.txt`、`article.json`、`page.html`、`run.json`。控制台打印Cookie 名称与长度（值已隐藏） 和正常正文。只有 HTTP 200 且标题与正文均有文本才报告成功。失败时保存 `failure.html` 和失败报告，不使用旧正文替代结果。

```powershell
..\..\.venv\Scripts\python.exe -m unittest -v test_main.py
```

[本版 skill](skills/lzu-rs-node-env/SKILL.md) 带有可独立运行的代码副本及[环境分析](skills/lzu-rs-node-env/references/investigation.md)。环境接口和版本检查可能随站点调整，需要重新验证。官方产品代数没有核实，表述为瑞数 VMP 校验。

环境框架来源：[sdenv](https://github.com/pysunday/sdenv)、[sdenv-jsdom](https://github.com/pysunday/sdenv-jsdom)。来源及许可说明见 `THIRD_PARTY_NOTICES.md`。
