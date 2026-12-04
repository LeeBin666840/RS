---
name: nmpa-rs-node-env
description: 使用 requests 加 Node.js/sdenv 补环境获取国家药监局 www.nmpa.gov.cn 药品监管工作列表，执行当次瑞数 VMP 脚本生成 Cookie，不启动浏览器。用于该列表复现、学习补环境和排查执行时序，不代表已适配整个站点。
---

# 国家药监局 Node.js 补环境校验

目标为 `https://www.nmpa.gov.cn/yaopin/ypjgdt/index.html`。全部 HTTP 请求由 requests 发出，Node 只负责运行本轮原站校验脚本和导出 Cookie。当前验证范围是这个列表首页。

## 独立运行

源码位于 [scripts](scripts/)，不依赖原项目。Python 3.13、Node 24.3.0 已实测，Node 范围固定为 >=24.3.0 <25。在 scripts 目录执行：

```powershell
python -m pip install -r requirements.txt
npm.cmd ci --ignore-scripts
python -X utf8 main.py
```

保留 package-lock.json、.npmrc 和 Node 启动参数。忽略安装脚本配合 @napi-rs/canvas 及 V8 document.all 替代，避免额外本地编译。Linux/macOS 使用 npm；本任务只实测 Windows。

控制台打印完整生成 Cookie，不输出 Cookie 值或请求头和正常列表 text。输出 `list.txt/list.json/page.html/run.json`，默认在 scripts/output/requests。用最近 run.json 判断当前成功与否。

## 补环境流程

实现见 [scripts/rs_cookie.cjs](scripts/rs_cookie.cjs) 的中文注释；配置和协议的对照思路见 [references/investigation.md](references/investigation.md)。

1. 新 Session 首访并保留 acw_tc、…S 等服务端 Cookie。仅遇到 202/412 和 `$_ts` 才开始求解，下载本轮同源脚本。
2. Python 通过 stdin 传 HTML、脚本 URL 映射、UA 和完整 Cookie 属性，Node 返回 stdout JSON。不要把原站 console 输出混入这个 JSON。
3. sdenv CookieJar 保留 Domain/Path/Secure/HttpOnly；HttpOnly 不暴露给 document.cookie。ResourceLoader 只提供已下载脚本，不另起 Node 网络下载。
4. 解析 HTML 期间执行脚本，维持 meta/script 的顺序。beforeParse 校验 UA 一致。document.all 用 V8 `%GetUndetectable()` 提供特殊语义，要求 `--allow-natives-syntax`；Canvas 映射为 @napi-rs/canvas。
5. 当前等待 750 ms 后导出 CookieJar、关闭 DOM。Python 检查相对初始 Cookie 确有新值，回填属性并再次请求；不能把等待结束当作通过。
6. 同时验证真实 HTTP 200、标题“药品监管工作”和有效日期/标题/链接记录，再输出正常 text。

本实现运行原站 JS，不手写 Cookie AES 链；sdenv 的部分 API 是兼容桩，不能等同于完整 Chrome。当前 T Cookie 前缀/长度不能用于推断官方产品代数。

## 验收与维护

```powershell
python -m unittest -v test_main.py
node --check rs_cookie.cjs
```

本次 5 项离线测试和语法检查通过；两次新 Session 均 412 → 200、20 条记录、343 字符 T Cookie，diagnostics 为空。不读取历史成功 Cookie。每轮只求解一次，再次请求仍拒绝则报告失败，检查 run.json/failure.html 和 Node stderr/diagnostics。

空节点错误优先检查 HTML 解析时序和资源映射；UA 失败检查请求头是否改变；没有新 Cookie 则检查依赖版本、document.all 与脚本异常。若变更站点或脚本构建，重新以真实响应验收。

修改维护源码后同步本 skill 的 scripts。导出包保留 THIRD_PARTY_NOTICES.md、锁文件与 .npmrc，排除 node_modules、缓存、输出和历史 Cookie。

## 公开版隐私约定

仅输出 Cookie 名称与长度，不输出真实值或完整请求头。会话值只用于本机请求；验证码状态、原始响应和诊断数据不提交。发布的 fixtures 是人工合成样本，不能当作实站成功证据。仅在明确授权范围内运行。
