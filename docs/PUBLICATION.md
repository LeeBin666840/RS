# 公开副本处理记录

本次只导出源代码、文档、合成测试数据与八份独立 skill。保留四个平台的目录和两种实现，不重新发布开发机器上的历史抓取产物。

## 会话与个人数据

- 不提交任何 output、diagnostics、验证码、session、HAR、日志、抓取网页、原站混淆脚本、node_modules、虚拟环境、IDE 配置或旧打包文件。
- 八个公开入口只显示 Cookie 名称与长度。真实值仍参与本机会话，不打印或写入普通运行报告；去重验收使用 SHA-256 摘要，而不是解析包含原值的控制台日志。
- 海关状态文件需要保留 Cookie 和业务配置才能复用验证码会话，默认只写入被忽略的 output。使用者如指定其他路径，仍须自行将它作为敏感文件管理。
- Node 桥接的 stdout 是 Python 内部读取的 JSON 数据通道，不能把它当普通日志公开；主入口不转发该通道中的 Cookie。失败日志也不回显 Node 的原始 stderr。
- 合成掩码记录、测试响应和自编 AST 脚本替代开发期采集样本。公开测试常量不用于实际登录或鉴权。
- 提交使用 GitHub noreply 邮箱，不带本机路径、IDE 用户信息或历史运行记录。

## 发布前检查

检查待提交文件路径和内容：Cookie 字面量、令牌格式、私钥、Authorization 常量、个人 Windows 路径、未声明为合成数据的夹具，以及禁止发布的目录和文件类型。检查器只显示文件名/规则名，不打印匹配值。

此外对本机已发现的历史 Cookie 做精确值比对，核对八份 skill 的源码快照和待提交树；原始值与比较清单留在本机。该检查不表示穷尽了所有可能的敏感数据。

Git pre-commit 保护当前暂存内容；GitHub Actions 复查所有受跟踪文件，并运行离线测试。自动化不访问目标站点，不包含凭据或联网采集任务。

## 第三方权利与使用范围

保留 pysunday/rs-reverse 的 BSD-3-Clause 声明，依赖通过包管理器安装，不分发依赖目录。没有把自己未持有权利的网站完整脚本、页面、图片或文章作为仓库资产。数学常量、合成数据和本项目实现的许可不能代替对具体目标的使用授权。

本仓库的 BSD 许可证只处理相关代码的许可条件；不为访问第三方系统、处理个人数据或使用第三方内容提供授权，也不承诺任何用途必然合法。正式发布的法律判断仍需结合具体使用和适用规则。

若将来出现凭据误提交，应优先撤销或轮换，并评估历史、fork 和缓存中的副本；单删当前文件不能保证清除历史。参考 [GitHub 敏感数据处理说明](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository)。许可背景见 [GitHub 仓库许可说明](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/licensing-a-repository)。
