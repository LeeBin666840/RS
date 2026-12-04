# RS：协议与配置解码学习代码

按平台保存纯 Python 和 Node.js/sdenv 两种实现，配有中文注释、离线测试及独立 skill。代码仅用于获得明确授权的研究、复现与测试；公开 URL 或“学习用途”声明不等于取得站点授权。本仓库与相关机构、产品及依赖作者无隶属或背书关系。

| 平台 | 纯 Python | 补环境 | 已记录的范围 |
| --- | --- | --- | --- |
| [兰大新闻](兰大新闻/README.md) | [main.py](兰大新闻/纯算版/main.py) | [main.py](兰大新闻/补环境版/main.py) | 指定新闻模板 |
| [国家药监局](国家药监局/README.md) | [main.py](国家药监局/纯算版/main.py) | [main.py](国家药监局/补环境版/main.py) | 药品监管工作列表 |
| [海关企业信用公示](海关企业信用公示/README.md) | [main.py](海关企业信用公示/纯算版/main.py) | [main.py](海关企业信用公示/补环境版/main.py) | 首页；另有纯 Python 查询协议与外部验证码接入 |
| [深圳大学总医院](深圳大学总医院/README.md) | [main.py](深圳大学总医院/纯算版/main.py) | [main.py](深圳大学总医院/补环境版/main.py) | 指定公开栏目 |

纯 Python 版不运行 Node.js、sdenv、浏览器或外部 JS 引擎；esprima 只解析 AST，受限配置求值器和加密由 Python 完成。补环境版由 requests 请求、Node.js/sdenv 执行本轮脚本。适配绑定各自构建，未知版本停止；不宣称通用支持或确认官方产品代数。

## 本地准备

Python 3.13 已在开发环境测试：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe tools/run_offline_tests.py
```

macOS/Linux 使用 `.venv/bin/python`。补环境首次运行还需 Node.js 24.3.x–24.x，并在对应 `补环境版` 目录执行 `npm ci --ignore-scripts`；保留锁文件、`.npmrc` 与桥接启动参数。依赖及二进制均不随仓库提交。

需要在线研究时，应先确认授权和目标规则，再在本机运行相应入口，例如：

```powershell
.\.venv\Scripts\python.exe -X utf8 "深圳大学总医院\纯算版\main.py"
```

入口只按有限步骤请求指定目标，不自动循环尝试访问限制。打印正常 text 和 Cookie 名称/长度，**不打印 Cookie 值或完整请求头**。结果写入各版 `output/`，由 `.gitignore` 排除。运行记录、响应、验证码和 `session.json` 仍可能含敏感数据，留在本机，不应手动上传。

## 已知验证范围

本次公开副本的 **102 项平台离线测试与 5 项发布保护测试通过**。自动化流程只运行离线测试，不访问这些目标站点。

平台文档中的 412 → 200、记录数等为历史开发记录，不保证当前在线可用；原始证据不随仓库发布。海关企业查询尚未取得有效验证码后的企业数据成功结果，曾遇到 HTTP 400 访问限制；验证码识别由调用方自己的项目提供，本仓库不包含识别服务或凭据。

测试数据全部为人工合成样本；`TEST_ONLY_KEY_16` 等是公开测试常量，不是服务凭据。仓库不包含个人 Cookie、JSESSIONID、动态 AES 密钥、真实验证码、HAR、抓取 HTML、网站完整 JS、虚拟环境、node_modules 或旧 ZIP。

## Skill 与维护

每版 `skills/` 保存对应 SKILL.md、参考说明及独立源码快照。维护源码位于版本目录，运行各平台 `sync_skills.py` 同步快照；生成的 `dist/` ZIP 不提交。

提交前启用本地保护并检查暂存区：

```powershell
git config core.hooksPath .githooks
python tools/check_publication.py --staged
```

CI 另检查所有受跟踪文件。规则检查有覆盖范围限制，不能替代对提交内容和历史的人工审阅。

## 来源与发布说明

本项目新增代码使用 [BSD-3-Clause](LICENSE)，移植部分和依赖保留各自许可与归属，详见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) 及各版同名文件。没有把第三方网站内容或网站品牌授权纳入本项目许可证。

[公开副本处理记录](docs/PUBLICATION.md) 说明脱敏、排除项和验证方式。删除 Cookie、保留许可及用途说明可以减少部分风险，不能保证没有投诉、侵权争议或其他法律责任。
