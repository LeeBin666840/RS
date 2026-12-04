# 国家药监局：两个独立学习版本

目标为 `https://www.nmpa.gov.cn/yaopin/ypjgdt/index.html`（药品监管工作列表首页）。所有新增代码、结果和 skill 都在本目录；项目原有的兰大两个版本继续保留。

| 版本 | HTTP 请求 | Cookie 计算 | 入口 | 独立 skill |
| --- | --- | --- | --- | --- |
| Python 算法版 | requests | Python 配置求值、TLV 和加密 | [main.py](纯算版/main.py) | [SKILL.md](纯算版/skills/nmpa-rs-python/SKILL.md) |
| 补环境版 | requests | Node.js + sdenv 执行本轮原站 JS | [main.py](补环境版/main.py) | [SKILL.md](补环境版/skills/nmpa-rs-node-env/SKILL.md) |

两个版本都不启动浏览器。纯 Python 版运行时不调用 Node.js、sdenv 或 JS 执行引擎；它使用 Python 实现的受限 AST 求值器处理配置中的运算，AES 使用 PyCryptodome。开发对照阶段使用了 Node 参考样本来确认配置与字段布局，最终 Python 运行链独立。

## 直接运行

在项目根目录，使用现有虚拟环境：

```powershell
.\.venv\Scripts\python.exe -X utf8 国家药监局\纯算版\main.py
.\.venv\Scripts\python.exe -X utf8 国家药监局\补环境版\main.py
```

控制台打印本轮 `NfBCSins2OywT` 的完整值、Cookie 名称与长度（值已隐藏）、状态序列以及正常列表 text。输出分别在两版自己的 `output/requests` 中：

- `list.txt`：本页日期、标题、完整链接，方便直接阅读。
- `list.json`：结构化记录及本次计算元数据；不保存完整 Cookie。
- `page.html`：通过校验后的原始 HTML。
- `run.json`：最近一次运行是否成功、状态、条数和计算引擎。失败时另存 `failure.html`，不要把旧列表当作本次成功结果。

本次验收每版分别建立两次新 Session，四轮都是 **412 → 200、20 条记录**，四个新 Cookie 均不同，两版结果一致。Python 两轮在禁止 `subprocess.Popen` 的条件下通过。记录见 `verification.json`（运行时本机生成，未随仓库发布），可手动再次验证：

```powershell
.\.venv\Scripts\python.exe -X utf8 国家药监局\verify_live.py
```

该验收脚本要求完整覆盖 412 → 200；若服务器将来直接放行、更新列表或变更校验构建，需要结合当次响应判断，不能将所有差异一律归为算法失败。

## 从新环境安装

Python 3.13、Node 24.3.0 已在本环境验证。纯 Python 只安装自己的 requirements；补环境版另外需要锁定的 npm 依赖。

```powershell
python -m pip install -r 国家药监局\纯算版\requirements.txt
python -m pip install -r 国家药监局\补环境版\requirements.txt
Set-Location 国家药监局\补环境版
npm.cmd ci --ignore-scripts
```

Node 安装忽略依赖的构建脚本，通过 `@napi-rs/canvas` 和 V8 内部对象替代本次用不到的本地构建步骤；请保留 Node 24 范围、锁文件以及启动参数 `--allow-natives-syntax`。

## 对照学习

先看 [适配记录](ADAPTATION.md)，再对照以下核心代码：

1. [Python main.py](纯算版/main.py)：同一 Session 保存服务端的 `acw_tc`、`…S`，下载校验 JS，计算 `…T` 后再次请求。
2. [solver.py](纯算版/rs_python/solver.py)：Cookie 六阶段计算总流程，逐段中文注释。
3. [configuration.py](纯算版/rs_python/configuration.py)：静态表解码、动态任务修正、8 字节偏移、当前构建资源映射。
4. [codegen.py](纯算版/rs_python/codegen.py) 与 [vm.py](纯算版/rs_python/vm.py)：生成原脚本文本，使用 Python 求值器完成配置任务。
5. [crypto.py](纯算版/rs_python/crypto.py)：变长长度、TLV、固定 Huffman 树、PKCS#7、AES-CBC。
6. [rs_cookie.cjs](补环境版/rs_cookie.cjs)：补环境版的 CookieJar、document.all、Canvas、离线脚本加载和页面执行时序。

详细步骤也分别放在两个 skill 的 references 中，skill 的 scripts 为可独立分发的源码快照，导出包在各版 `dist` 下。维护时应同步源码快照，保留第三方许可证。

## 验证与适配范围

在各版本目录运行：

```powershell
# 纯算版：14 项离线测试
python -m unittest -v test_main.py test_rs_python.py
# 补环境版：5 项列表解析测试，另检查 JS 语法
python -m unittest -v test_main.py
node --check rs_cookie.cjs
```

当前验证的是这一个列表首页；未批量抓取分页和详情。Python 算法绑定当前校验脚本 SHA-256，脚本构建改变会明确停止，需重新确认资源编号、字段布局和兼容指纹。不能由本页成功推断整个 NMPA 平台均适配。

当前可以确认是瑞数 VMP 校验结构；官方产品代数没有可靠证据，不能由 Cookie 后缀、前缀或长度判断。
