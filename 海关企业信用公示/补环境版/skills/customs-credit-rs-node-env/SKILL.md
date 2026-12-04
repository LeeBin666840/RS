---
name: customs-credit-rs-node-env
description: 用 requests 加 Node.js/sdenv 补环境计算 credit.customs.gov.cn 海关企业信用公示首页的瑞数 VMP Cookie，不启动浏览器。用于该首页复现、环境与执行时序排查，以及与纯 Python 算法对照；不包含企业查询验证码或其他海关平台的完整适配。
---

# 海关企业信用首页：Node 补环境

目标为 `https://credit.customs.gov.cn/ccppwebserver/pages/ccpp/html/ccppindex.html`。全部 HTTP 请求由 requests 发出，Node 运行本轮原站校验 JS，导出 P Cookie 后仍由同一 Session 再请求。当前范围为首页。

## 独立运行

源码和锁文件在 [scripts](scripts/)，不依赖原项目其他平台。Python 3.13、Node 24.3.0 已实测，Node 范围为 >=24.3.0 <25。在 scripts 目录执行：

```powershell
python -m pip install -r requirements.txt
npm.cmd ci --ignore-scripts
python -X utf8 main.py
python -m unittest -v test_main.py
node --check rs_cookie.cjs
```

控制台输出本轮完整 Cookie、请求头和正常首页 text；结果在 output/requests 下的 page.html/page.txt/page.json/run.json。查看最近 run.json，不能用历史页面证明本次成功。

## 环境与请求流程

中文注释见 [rs_cookie.cjs](scripts/rs_cookie.cjs)，协议对照见 [references/investigation.md](references/investigation.md)。

1. 新 requests.Session 首访，保留服务端 O 的完整属性；在 202/412 且 HTML 含 $_ts 时下载当前同源外部 JS。
2. stdin JSON 传 HTML、真实脚本 URL 映射、UA、Cookie 属性。stdout 只能是一份 Cookie JSON，原站 console 应进入受限 diagnostics。
3. CookieJar 保留 Domain/Path/Secure/HttpOnly。O 随 HTTP 请求发送，但 HttpOnly 不应被 document.cookie 读取。
4. 在解析 HTML 期间执行原站脚本，维持 meta/script/事件时序。ResourceLoader 只返回 requests 已下载资源，不从 Node 另发网络下载。
5. Canvas 重定向到 @napi-rs/canvas；document.all 用 V8 %GetUndetectable()，所以保留 --allow-natives-syntax。npm ci 忽略安装脚本，与锁定依赖/替代实现配套。
6. 当前等 750 ms 读取 CookieJar，确认相对初始 Cookie 生成新值，回填同一 Session，再以真实 HTTP 请求验收 200、正确标题和搜索控件。等待结束或出现 P 值本身都不能证明通过。

这条路径执行原站逻辑，不手写掩码或 AES，也不等同完整 Chrome。正常首页仍可含瑞数脚本，不能以 $_ts 是否消失判断成功。

## 验收和交付

本次 6 项页面/失败处理测试和 JS 语法检查通过；两次新 Session 均 412 → 200，diagnostics 为空，P Cookie 各为 343 字符且互不相同。只求解和重试一次；再次拒绝时保存失败信息并报告，不读取历史成功 Cookie。

没有新 Cookie 时检查依赖、document.all、Canvas 和脚本异常；空节点错误检查解析时序、同源脚本映射。站点更新后重新以真实响应验收。

保留独立源码、package-lock.json、.npmrc 和 THIRD_PARTY_NOTICES.md。维护源码变更后同步 scripts；打包排除 node_modules、缓存和输出。企业查询还有图片验证码，本 skill 没有验证验证码提交或企业数据接口，具体产品代数也未核实。

## 企业查询扩展

本补环境版保持首页能力。新增企业查询由旁边纯算版实现，支持外部验证码项目接入，详见 [企业查询说明](references/企业查询说明.md)。独立分发本 skill 时不附带纯算版客户端，不能声称本版已实现企业查询。最后一次纯算查询复测为 HTTP 400 访问限制，未验收有效验证码后的企业结果。

## 公开版隐私约定

仅输出 Cookie 名称与长度，不输出真实值或完整请求头。会话值只用于本机请求；验证码状态、原始响应和诊断数据不提交。发布的 fixtures 是人工合成样本，不能当作实站成功证据。仅在明确授权范围内运行。
