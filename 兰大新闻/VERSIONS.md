# 两个独立版本对照

| | Python 算法版 | Node.js 补环境版 |
| --- | --- | --- |
| 目录 | `纯算版` | `补环境版` |
| 运行入口 | `纯算版/main.py` | `补环境版/main.py` |
| Cookie 核心 | `rs_python/solver.py` 及其配置、VMP、加密模块 | `rs_cookie.cjs`，执行原站 JS |
| HTTP | requests.Session | requests.Session |
| JS 运行时 | 不需要 Node 或外部 JS 引擎 | Node.js 24 + sdenv |
| 浏览器 | 不启动 | 不启动 |
| Skill | `纯算版/skills/lzu-rs-python/SKILL.md` | `补环境版/skills/lzu-rs-node-env/SKILL.md` |
| 输出 | 各自的 `output/requests` | 各自的 `output/requests` |

从项目根目录，使用现有虚拟环境：

```powershell
.\.venv\Scripts\python.exe 兰大新闻\纯算版\main.py
.\.venv\Scripts\python.exe 兰大新闻\补环境版\main.py
```

若补环境版尚未安装 npm 依赖，在 `补环境版` 目录执行 `npm.cmd ci --ignore-scripts`。两个目录均可单独复制，其 README 给出了独立安装步骤。

建议先对照两个 main.py 的 calculate_cookies：网络层和正文提取基本一致，差别在于它们怎样生成 Cookie。随后分别进入 Python 的 solver.py 和 Node 的 rs_cookie.cjs。

两个目录互不引用实现代码，skill 各自包含可运行的源码快照与说明。根目录的重复实现和旧导出已清理，统一从这两个目录学习与运行；历史抓取结果迁移后保留在本平台目录 output。Node 版依据先前聊天中的代码恢复，包锁重新生成；随机 Cookie 值不用于两个版本的相等性比较。

本次恢复验收：两个版本的新会话均为 `412 -> 200`、正文均为 1082 字符且去除空白后相同；Python 版 11 项离线测试通过，补环境版 4 项通过。对比报告见 `output/version-comparison.json`（运行时本机生成，未随仓库发布），各目录另有独立的 `output/requests/verification.json`。

两个 skill 压缩包分别保存在 `纯算版/dist/lzu-rs-python.zip` 和 `补环境版/dist/lzu-rs-node-env.zip`，不含虚拟环境、node_modules、缓存或历史 Cookie。

## 按注释阅读 Python 算法版

1. [solver.py](纯算版/rs_python/solver.py) 的 `make_cookie`：先看总链路，区分动态参数、固定兼容项与实际密钥。函数按六个阶段注释。
2. [configuration.py](纯算版/rs_python/configuration.py) 的 `Configuration.offset`：理解 cd 的任务区/配置区、cp3 派生掩码、动态任务替换以及 8 字节偏移的来源。
3. [codegen.py](纯算版/rs_python/codegen.py) 的 `Coder.run`：理解为什么原样生成代码、换行和 debugger 都影响校验，为什么洗牌不能改成另一种等价写法。
4. [vm.py](纯算版/rs_python/vm.py) 的 `Engine`：查看 Python 如何处理受支持的 AST 运算，特别是空数组真值、32 位整数、无符号右移、前后缀自增和调用帧。它不是完整 JS 引擎实现。
5. [crypto.py](纯算版/rs_python/crypto.py)：跟踪固定 Huffman 树、补位、变长整数、TLV、PKCS#7 和 CBC；再回到 solver 的第 4～6 段串起双层加密。

| 阶段 | 主要输入 | 主要输出 |
| --- | --- | --- |
| 动态代码生成 | 原始 JS 静态表、nsd | 原样源码、任务树文本、cp3 |
| 配置解码 | cd、cp3、任务结构 | 8 字节偏移，再解出 45 项配置 |
| 指纹与组装 | 配置、uid、时间、随机数、兼容配置 | TLV 字节明文 |
| 内层 | 明文、key[2] 前 16 字节、key[17] | Huffman/XOR 后的内层 AES-CBC 密文 |
| 外层 | 时间及动态字段、内层密文、key[16]、新 IV | 带 CRC 的外层密文，再编码为 P Cookie |

特别留意：cp3 与 uid 是两种不同的代码校验；配置区的 XOR 覆盖整段且循环使用 8 字节偏移，内层加密前的 XOR 却只处理压缩结果前 16 字节。两处不能混为一谈。

## 按注释阅读补环境版

先看 [main.py](补环境版/main.py) 的 `calculate_cookies`，再看 [rs_cookie.cjs](补环境版/rs_cookie.cjs)。重点是 Cookie 属性、stdin/stdout JSON 边界、document.all 特殊语义、Canvas 后端、离线 ResourceLoader 和 HTML 解析时序。

两版本轮修改仅添加注释、文档字符串和格式调整；用去掉注释后的 AST 对比核对了可执行逻辑未变。测试及实时验收结果见 `output/annotation-validation.json`。
