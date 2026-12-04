# 补环境版本的原理与已知边界

## 请求链

首次 GET 返回 412，同时下发服务端 O Cookie；HTML 给出动态 meta、`$_ts.nsd`、`$_ts.cd` 和外部 JS。requests 下载本次 JS，再把完整材料通过 stdin 交给 Node。

sdenv/sdenv-jsdom 负责构建 DOM 与浏览器对象接口，运行脚本并生成 P Cookie。Node 通过 stdout JSON 返回 Cookie。Python 保留原 Session，携带 O/P 再次 GET；必须取得 200 且正文存在才算成功。

整个过程没有启动 Chrome、Edge、Playwright 或 Selenium。Node 内的 window 是 DOM 仿真对象。

## 关键环境处理

| 部分 | 当前做法 |
| --- | --- |
| DOM/生命周期 | 在 HTML 解析过程中执行脚本，保留 meta、script 和事件顺序 |
| Cookie | CookieJar 保留 HttpOnly、Secure、Domain、Path；HttpOnly 不暴露给页面 JS |
| navigator/函数特征 | 框架提供 UA、平台、原型和 native 字符串等兼容；HTTP UA 与本地 navigator 保持一致 |
| window | 框架处理引用和部分 Node 内部属性暴露 |
| document.all | 用 `%GetUndetectable()` 提供特殊类型和布尔语义；需要 `--allow-natives-syntax` |
| Canvas | 将 canvas 依赖重定向至带预编译包的 @napi-rs/canvas |
| 资源加载 | 离线 ResourceLoader 只读由 requests 提供的脚本，无网络回退 |

document.all 应满足 typeof 为 undefined、布尔值 false、与 null 宽松相等、却不严格等于 undefined。普通 JS 对象不能仅靠增加字段模拟全部语义。

本项目在 sdenv 加载特定 document.all 辅助模块时提供 V8 对象，因此可跳过默认的 C++ 编译。模块加载函数在 DOM 构造后恢复。V8 内部接口及依赖路径有版本约束，所以锁定依赖并使用 Node 24。

## 真实踩过的问题

- 普通 jsdom 能生成 343 字符 Cookie，但二次请求仍为 400，说明长度正确不等于校验通过。
- 在完整 DOM 已解析后手动执行 script 曾出现 appendChild 空节点错误，后来使用解析期间执行脚本的方式。
- 日志不能混入 Node stdout，否则 Python 无法解析 Cookie JSON；原站 console 通过 VirtualConsole 接管。
- 保留 Cookie 的 HttpOnly 属性很重要，不能把服务端 O Cookie直接暴露为可读取的 document.cookie。

没有逐个移除环境项做必要性证明，不能把每项兼容都说成必不可少。Worker、存储等部分 API 是桩实现，不能将它描述成真实完整的浏览器。

## 与 Python 算法版对照

本版：保留并执行原站 JavaScript，重点是环境和生命周期兼容。

Python 版：用 Python 重建动态代码校验值、配置解码与密钥表，再组装 TLV，执行 Huffman、异或、双层 AES-CBC、CRC 和自定义编码。

两个版本只要求取得同一正常正文；随机数、运行时状态和 Cookie 值不应要求一致。本版恢复依据为当前聊天记录中的先前代码，依赖锁文件重新生成，验证结果以本目录最新 output/requests/run.json 为准。

## 来源

- [sdenv](https://github.com/pysunday/sdenv)：补环境框架。
- [sdenv-jsdom](https://github.com/pysunday/sdenv-jsdom)：配套 DOM 实现。
- [jsdom](https://github.com/jsdom/jsdom)：DOM、CookieJar、ResourceLoader 和脚本执行机制。
- [@napi-rs/canvas](https://github.com/Brooooooklyn/canvas)：Canvas 后端。

当前只确认瑞数 VMP 特征，未核实官方产品代数。未使用最初无法访问的 Gitee 仓库。
