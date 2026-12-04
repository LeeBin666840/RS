/*
 * 补环境版的计算入口。阅读顺序：输入 JSON -> 建 CookieJar -> 建 DOM/补环境
 * -> 解析期间执行原站 JS -> 从 CookieJar 取值 -> stdout 返回 JSON。
 *
 * 与 Python 算法版的区别：这里保留并运行原站的校验 JS，由 sdenv 提供它需要
 * 的对象和接口；不在这里手写 TLV/AES 计算链。所有 HTTP 请求仍由 main.py 发出，
 * 不启动真实/无头浏览器。框架中的部分 API 是兼容桩，并不等于完整 Chrome。
 */
'use strict';

const fs = require('node:fs');
const path = require('node:path');
const Module = require('node:module');

function main(input) {
  // canvas 后端的原生二进制来自 npm 平台包。忽略默认安装脚本，避免为
  // sdenv 的 document.all 辅助模块和 node-canvas 额外配置 C++ 编译环境。
  const canvas = require('@napi-rs/canvas');
  const originalLoad = Module._load;
  // 只在加载当前 sdenv 的特定辅助模块时替换实现，不是修改原站校验源码。
  // document.all 的特殊语义：typeof 为 undefined、布尔转换为 false、
  // 与 null 宽松相等，但又不严格等于 undefined。普通对象无法仅靠字段模拟。
  // %GetUndetectable() 创建 V8 特殊对象，因此 Node 必须带 --allow-natives-syntax。
  // 这是内部接口，依赖锁文件/Node 24 的兼容性约束不能随意移除。
  Module._load = function (request, parent, isMain) {
    if (request === '../../build/Release/documentAll' &&
        parent?.filename.endsWith(path.join('sdenv', 'browser', 'chrome', 'document.js'))) {
      return {
        getDocumentAll(properties) {
          const value = new Function('return %GetUndetectable();')();
          Object.assign(value, properties);
          return value;
        },
      };
    }
    // sdenv-jsdom 请求 canvas 时，提供已安装的 @napi-rs/canvas 后端。
    if (request === 'canvas') return canvas;
    return originalLoad.call(this, request, parent, isMain);
  };

  let dom;
  const errors = [];
  // 原站 JS 经常会输出 console 内容。统一收集有限诊断，避免污染 stdout，
  // 因为 Python 端会将整个 stdout 当作一份 JSON 解析。
  const note = error => {
    const message = String(error?.name || 'ScriptError').slice(0, 80);
    if (!errors.includes(message) && errors.length < 5) errors.push(message);
  };
  try {
    const { jsdomFromText, jsdom } = require('sdenv');
    const jar = new jsdom.CookieJar();
    // 服务端 Cookie（本平台含 S 与 acw_tc） 随请求发送，但若带 HttpOnly，不应出现在 document.cookie。
    // Domain、Path、Secure 同样影响哪些 URL 能访问/发送该 Cookie。
    for (const cookie of input.cookies) {
      let value = `${cookie.name}=${cookie.value}; Path=${cookie.path || '/'}`;
      if (cookie.domain) value += `; Domain=${cookie.domain}`;
      if (cookie.secure) value += '; Secure';
      if (cookie.httpOnly) value += '; HttpOnly';
      jar.setCookieSync(value, input.url);
    }
    class OfflineLoader extends jsdom.ResourceLoader {
      fetch(url) {
        // 按真实绝对 URL 查 Python 提供的脚本映射。这里故意不调用 super.fetch，
        // 因此不会由 Node 私自发起第二条下载链，未提供的资源直接忽略。
        if (Object.hasOwn(input.scripts, url)) {
          return Promise.resolve(Buffer.from(input.scripts[url], 'utf8'));
        }
        return null;
      }
    }
    const quiet = () => {};
    dom = jsdomFromText(input.html, {
      url: input.url,
      cookieJar: jar,
      // 这是 jsdom 的选项名，表示允许执行页面脚本；执行的是原站提供的 JS。
      // 在 HTML 解析期间执行，才能让 meta/script/DOMContentLoaded 等时序接近原页。
      // 先构造完整 DOM 再手动逐个 eval，在此前分析中曾导致空节点错误。
      runScripts: 'dangerously',
      resources: new OfflineLoader(),
      consoleConfig: { log: quiet, warn: quiet, info: quiet, table: quiet, error: note },
      beforeParse(window) {
        // 请求头与 navigator.userAgent 对齐，避免同一轮校验看到两套 UA。
        // 当前 UA 采用已锁定 sdenv 的兼容配置，不读取本机浏览器资料。
        if (window.navigator.userAgent !== input.user_agent) {
          throw new Error('requests User-Agent does not match the local JS environment');
        }
      },
    });
    // 给当前构建的异步校验任务留 750ms，再读取 CookieJar。
    // 时间到并不等于校验通过：Python 还会检查是否生成新值并请求服务端验证 200。
    setTimeout(() => {
      const cookies = jar.getCookiesSync(input.url).map(cookie => ({
        name: cookie.key, value: cookie.value, domain: cookie.domain,
        path: cookie.path, secure: cookie.secure, httpOnly: cookie.httpOnly,
      }));
      // 关闭的是仿真 DOM 对象；从始至终没有创建浏览器进程。
      dom.window.close();
      // 写完 JSON、确认 stdout 排空后退出，防止页面定时器让 Node 一直驻留。
      process.stdout.write(JSON.stringify({ cookies, diagnostics: errors }), () => process.exit(0));
    }, 750);
  } finally {
    // DOM 构造结束即恢复模块加载函数，不把临时替换保留成全局长期行为。
    Module._load = originalLoad;
  }
}

try {
  // 文件描述符 0 为 stdin。令牌通过管道传入，不出现在进程命令行参数中。
  main(JSON.parse(fs.readFileSync(0, 'utf8')));
} catch (error) {
  process.stderr.write(`Cookie calculation failed: ${error.message}\n`);
  process.exitCode = 1;
}
