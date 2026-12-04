# 兰大新闻校验：两个独立学习版本

| 版本 | 运行入口 | 主要计算入口 | 独立 Skill |
| --- | --- | --- | --- |
| Python 算法版 | [main.py](纯算版/main.py) | [solver.py](纯算版/rs_python/solver.py) | [SKILL.md](纯算版/skills/lzu-rs-python/SKILL.md) |
| Node.js 补环境版 | [main.py](补环境版/main.py) | [rs_cookie.cjs](补环境版/rs_cookie.cjs) | [SKILL.md](补环境版/skills/lzu-rs-node-env/SKILL.md) |

两个版本均使用 requests 获取网页，输出Cookie 名称与长度（值已隐藏）、正常正文 text 和各自的结果文件。区别在于 Cookie 的计算方式：Python 版还原配置和加密链，补环境版在 Node.js/sdenv 中执行原站脚本；两者都不启动浏览器。

核心源码已加详细中文注释。建议先看 [VERSIONS.md](VERSIONS.md) 的阅读路线，再进入对应文件。

从项目根目录复用已有虚拟环境：

```powershell
.\.venv\Scripts\python.exe 兰大新闻\纯算版\main.py
.\.venv\Scripts\python.exe 兰大新闻\补环境版\main.py
```

安装与各版约束见各自 README。若缺 Python 依赖，按对应版本的 requirements.txt 安装；补环境版首次还需在 补环境版 中运行 `npm.cmd ci --ignore-scripts`。

维护源码只保留在两个版本目录。根目录原先重复的 Python 代码、旧 skill 和旧导出包已清理；共享 `.venv`、项目配置和历史 `output` 保留。各 skill 的 scripts 是可独立分发的源码快照，随维护源码同步，不单独修改。

运行 `python 兰大新闻/sync_skills.py` 可同步两份 skill 源码快照并重新打包。
