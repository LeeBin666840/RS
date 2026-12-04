# 深圳大学总医院：瑞数栏目两种实现

目标是 [提升患者就医感受十二项行动栏目](https://sugh.szu.edu.cn/Html/News/Columns/624/Index.html)。这是**深圳大学总医院**的 `sugh.szu.edu.cn`，与 `www.szu.edu.cn` 大学首页是不同子站。前面的大学首页直连代码保留在旁边“深圳大学”目录。

| 版本 | 入口 | Cookie 计算 | 独立 skill |
| --- | --- | --- | --- |
| 纯算版 | [main.py](纯算版/main.py) | Python 配置解码、字段组装、LCG、Huffman 和 AES | [sugh-rs-python](纯算版/skills/sugh-rs-python/SKILL.md) |
| 补环境版 | [main.py](补环境版/main.py) | Node.js + sdenv 执行本轮原站脚本 | [sugh-rs-node-env](补环境版/skills/sugh-rs-node-env/SKILL.md) |

两版均由 requests 发出全部 HTTP 请求，不启动浏览器。纯算版不调用 Node.js、sdenv、外部 JS 引擎或其他平台目录；Python esprima 仅解析 AST，受限 Python 求值器处理配置任务，AES 使用 PyCryptodome。

## 直接运行

从 RS 项目根目录执行：

```powershell
.\.venv\Scripts\python.exe -X utf8 "深圳大学总医院\纯算版\main.py"
.\.venv\Scripts\python.exe -X utf8 "深圳大学总医院\补环境版\main.py"
```

本地依赖已准备。新环境分别安装对应 `requirements.txt`；补环境版另外在本版目录运行 `npm.cmd ci --ignore-scripts`。已验证 Python 3.13、Node 24.3.0，保留锁文件、`.npmrc` 和 `--allow-natives-syntax`。

控制台输出F2RPud6G9GkQP 名称与长度（值已隐藏），不输出 Cookie 值或请求头、状态序列及正常列表 text。服务端 O Cookie 保留在同一 Session，HttpOnly 属性不交给仿真 JS 读取。输出在每版自己的 `output/requests`：

- `list.txt` / `list.json`：本页日期、标题及完整链接。原栏目有微信公众号外链，只输出、不继续抓取。
- `page.html` / `page.txt` / `page.json`：原始 HTML、列表文本与计算元数据。
- `run.json`：当次结果。失败写失败报告和 `failure.html`，不能把历史列表当成当前成功。

可传 `--output output/current --timeout 30`。当前只验收给定栏目页，不提供分页、详情、登录、挂号或其他业务接口。

## 验收与学习

2026-12-03，`新会话记录`（运行时本机生成，未随仓库发布）：两版各两轮，四轮均 **412 → 200、20 条、1998 字符**，四枚新 P Cookie 不同，所有列表文本相同。纯算两轮禁止 subprocess.Popen、os.system、os.startfile 后通过。P 为 343 字符，长度本身不是成功依据。

纯算版 18 项离线测试、补环境版 6 项通过；另检查桥接 JS 语法。分别在对应版本目录执行：

```powershell
# 纯算版
python -m unittest -v test_main.py test_rs_python.py test_masking.py
# 补环境版
python -m unittest -v test_main.py
node --check rs_cookie.cjs
```

先读 [ADAPTATION.md](ADAPTATION.md)，再按 `main.py` → `rs_python/solver.py` → `configuration.py` → `codegen.py`/`vm.py` → `masking.py`/`crypto.py` 阅读中文注释；对照补环境的 `rs_cookie.cjs`。

当前确认瑞数 VMP 特征，官方产品代数未核实。算法绑定当前脚本 SHA-256，更新时明确停止；不声称适用于该医院所有地址或所有瑞数站点。可手动运行 `python 深圳大学总医院/verify_live.py` 重新验收四个新会话，不自动周期请求。

两份 skill 包含独立源码快照、测试、参考说明和第三方许可，ZIP 在各自 `dist`。修改维护源码后运行 `python 深圳大学总医院/sync_skills.py` 同步打包。运行输出、Cookie 和动态 AES 密钥不打包。
