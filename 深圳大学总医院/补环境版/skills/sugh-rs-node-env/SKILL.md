---
name: sugh-rs-node-env
description: 使用 requests 与本地 Node.js/sdenv 执行 sugh.szu.edu.cn 深圳大学总医院栏目 624 的当前瑞数脚本，获取正常列表和 text。用于补环境运行与 Python 版对照，不启动浏览器。
---

# 深圳大学总医院：Node.js 补环境

目标为 `https://sugh.szu.edu.cn/Html/News/Columns/624/Index.html`，医院名称是深圳大学总医院，不是 www.szu.edu.cn 大学首页。

代码、锁文件与测试在 [scripts](scripts/)，可独立复制。Python 3.13、Node 24.3.0 已实测，在 scripts 目录执行：

```powershell
python -m pip install -r requirements.txt
npm.cmd ci --ignore-scripts
python -X utf8 main.py
python -m unittest -v test_main.py
node --check rs_cookie.cjs
```

保留 Node 24 范围、package-lock.json、.npmrc 和 --allow-natives-syntax。当前组合是 sdenv 1.1.3、@napi-rs/canvas 1.2.1。

先看 [rs_cookie.cjs](scripts/rs_cookie.cjs) 和 [协议对照](references/investigation.md)。Python 下载本轮挑战及同源 JS，以 stdin JSON 传给 Node；Node 的 OfflineLoader 只消费已提供资源，不自行联网。CookieJar 保留 Domain/Path/Secure/HttpOnly，document.all 使用 V8 特殊对象，Canvas 用本地平台包，UA 与 requests 一致。DOM 按解析顺序执行原站 JS，等待当前任务后返回 Cookie。requests 在原 Session 回填 P 并重试一次。

控制台输出Cookie 名称与长度（值已隐藏）、实际 Cookie 头及正常列表 text。Cookie 计算完成仍须以 HTTP 200、正确医院/栏目标题和有效列表记录验收；出现脚本错误、空 Cookie、二次挑战时明确失败，不循环重试或读旧结果。

6 项离线测试通过；两个新会话实测 412 → 200，20 条、1998 字符，与纯 Python 列表相同。此版执行原站脚本，不把它称为纯算法还原；本 skill 不依赖另一平台目录或纯算版代码。

输出为 output/requests 下的 list.txt/list.json/page.html/page.txt/page.json/run.json。使用最近 run.json 判断当次结果，可传 --output/--timeout；失败保存 failure.html，历史列表不能代表本次成功。

当前范围仅指定公开栏目，不包含分页、文章详情、登录或挂号。链接可能指向微信公众号，仅输出、不继续访问。瑞数 VMP 特征已确认，官方代数未核实。升级后重新检查构建、生成代码、字段和加密流程，按实际服务端响应验收。

保留 THIRD_PARTY_NOTICES.md。维护源码更新后同步 scripts，打包排除依赖、缓存、运行结果、Cookie 和动态 AES key。

## 公开版隐私约定

仅输出 Cookie 名称与长度，不输出真实值或完整请求头。会话值只用于本机请求；验证码状态、原始响应和诊断数据不提交。发布的 fixtures 是人工合成样本，不能当作实站成功证据。仅在明确授权范围内运行。
