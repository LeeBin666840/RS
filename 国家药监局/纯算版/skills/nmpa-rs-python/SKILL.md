---
name: nmpa-rs-python
description: 使用 requests 和 Python 算法获取国家药监局 www.nmpa.gov.cn 药品监管工作列表，计算当前构建的瑞数 VMP Cookie，不依赖 Node.js、sdenv 或浏览器。用于该列表的复现、学习和故障排查，其他栏目及新脚本构建需要另行适配。
---

# 国家药监局 Python 校验与列表获取

目标为 `https://www.nmpa.gov.cn/yaopin/ypjgdt/index.html`。用新 Session 计算本轮 Cookie，并确认 HTTP 200、标题“药品监管工作”和有效列表记录。当前实现仅验证该列表首页。

## 运行与输出

源码随 skill 放在 [scripts](scripts/)，不需要原项目或 npm。Python 3.13 已实测；在 scripts 目录安装并运行：

```powershell
python -m pip install -r requirements.txt
python -X utf8 main.py
```

默认输出至 scripts/output/requests，也可传 `--output` 和 `--timeout`。控制台输出本轮Cookie 名称与长度（值已隐藏），不输出 Cookie 值或请求头和正常列表 text；文件为 `list.txt`、`list.json`、`page.html`、`run.json`。判断最近运行结果要看 run.json，不能把旧列表文件当作本次成功。

## 计算流程

按 [references/investigation.md](references/investigation.md) 阅读具体配置和加密结构，再跟进 [scripts/rs_python/solver.py](scripts/rs_python/solver.py) 六阶段中文注释。

1. 新 requests.Session 首访；保留服务端 `acw_tc`、`…S` 等 Cookie。仅在 202/412 且 HTML 含 `$_ts` 时求解。
2. 下载本次同源外部脚本，检查 SHA-256；从当前 HTML 提取 nsd/cd。脚本变更时明确报告并重新适配，不删除摘要检查。
3. Python 复现代码生成，保留 debugger 和原始字符顺序。cp3 用于配置任务解码；uid 由另外选择的两份代码文本求 CRC 得到，两者不可混用。
4. 解 cd 的任务区，经 Python AST 求值器得到 8 字节偏移，循环 XOR 后解析 45 项配置。当前数字表资源为 75、abs 为 58，不能整体平移原站编号。esprima 仅解析 AST，不运行 JS。
5. 用本轮密钥、时间、随机数和 uid 生成 TLV；固定 Huffman 压缩、前 16 字节 XOR、内层 AES-CBC；封装、CRC-32、外层随机 IV AES-CBC，最后自定义 Base64 加前缀 0。Cookie 名称前缀从配置取，客户端后缀为 T。
6. 将新 T Cookie 放回同一 Session，连同服务端 Cookie 请求列表。只有 200 和正常非空列表同时满足才能宣称成功。

指纹中的 UA、平台、尺寸等为当前验证通过的兼容配置，源码注明了固定项与未知语义；没有完整重建真实设备探测。当前描述为瑞数 VMP，官方产品代数未核实。

## 验收与维护

离线测试：

```powershell
python -m unittest -v test_main.py test_rs_python.py
```

本次 14 项通过。实时验收使用新 Session；可在测试进程 patch `subprocess.Popen` 为抛异常函数，再调用 `main.fetch_page`，确认无 Node 回退。本次两轮禁止子进程的验证均为 412 → 200、20 条记录、343 字符 T Cookie；这些是实测值，不是所有未来响应的固定条件。

失败时根据 run.json/failure.html 区分脚本构建变化、配置解码、资源缺失、网络错误、二次 412 和模板变化。仅生成同样长度的 Cookie 不算通过。保持只求解和重试一次的请求边界。

修改维护源码时同步本 skill 的 scripts。分发时保留 THIRD_PARTY_NOTICES.md，排除输出、缓存及历史 Cookie。

## 公开版隐私约定

仅输出 Cookie 名称与长度，不输出真实值或完整请求头。会话值只用于本机请求；验证码状态、原始响应和诊断数据不提交。发布的 fixtures 是人工合成样本，不能当作实站成功证据。仅在明确授权范围内运行。
