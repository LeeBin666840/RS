"""本站 Cookie 计算总入口：把当前挑战的动态参数变成可发送的 T Cookie。

建议先通读 make_cookie，再进入 configuration.py 查看配置如何解码。
计算链：nsd/cd -> 动态密钥表 -> 代码指纹与 TLV -> Huffman -> 异或
        -> 内层 AES-CBC -> 封装与 CRC-32 -> 外层 AES-CBC -> 自定义 Base64。

这是一份绑定当前脚本构建的 Python 实现：配置任务仍由 Python 求值器解释，
指纹使用已验证的兼容配置；没有启动 Node、浏览器或第三方 JS 执行引擎。
"""

import base64
import hashlib
import random
import re
import secrets
import time
import zlib
from urllib.parse import urlsplit
from .configuration import Configuration, decode64
from .crypto import read_length, length, pack_fields, compress, encrypt_cbc, decrypt_cbc

# 资源编号、字段布局与 debugger 插入规则都与这个脚本构建对应。
# 先检查摘要，再按已知布局解析；不能因为站点升级就直接删掉此限制。
SUPPORTED_SCRIPT_SHA256 = (
    "547a6d3e79ad889212fb97adbebc586f379b8b394fa303c50335a3efecf86821"
)
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
# 从 NMPA 成功样本还原的格式常量：3344 = 0x0D10，编码前缀为 "0"。
# 兰大对应的 2570/"a" 不适用于这里；这些不是缓存 Cookie 或当次密钥。
# FORMAT_PREFIX 只是编码格式前缀，不能据此推断瑞数官方产品的代数。
CUSTOMER_FLAG = 3344
FORMAT_PREFIX = "0"


def b4(n):
    """低 32 位按大端写成四字节；对应 JS 位运算截断后的序列化结果。"""
    return (int(n) & 0xFFFFFFFF).to_bytes(4, "big")


def b2(n):
    """低 16 位按大端写成两字节，用于 uid、尺寸和短整数。"""
    return (int(n) & 65535).to_bytes(2, "big")


def crc(data):
    """本站使用的无符号 CRC-32；这是校验和，不是密码学摘要或 MAC。"""
    return zlib.crc32(data.encode() if isinstance(data, str) else data) & 0xFFFFFFFF


def make_cookie(source, html, url):
    """输入本次外部 JS、412 HTML 和目标 URL，返回名称、值及非敏感元数据。

    source/html 必须来自同一轮挑战。不能把上一轮 cd、密钥或 uid 混进来。
    main.py 负责网络与 Session；本函数只做解析和计算，不发 HTTP 请求。
    """
    # 一、确认构建并提取当次挑战。nsd 决定代码生成的排列，cd 携带动态配置。
    if hashlib.sha256(source.encode("utf-8")).hexdigest() != SUPPORTED_SCRIPT_SHA256:
        raise ValueError("校验脚本版本已改变，需要重新适配 Python 算法。")
    nsd = int(re.search(r"\$_ts.nsd=(\d+)", html)[1])
    cd = re.search(r'\$_ts.cd="([^"]+)"', html)[1]
    conf = Configuration(source, nsd)
    # 这是脚本自己的字符表；前 64 个字符充当 Base64 的六位编码字母表。
    alphabet = next(s for s in conf.cp0 if s.startswith("qrcklm"))[:64]
    offsets, encrypted = conf.offset(cd, alphabet)
    # offset() 先解任务区并执行配置运算，返回 8 字节偏移及后续配置区。
    # 此处异或是循环覆盖整个配置区；不要与后面的“仅异或前 16 字节”混淆。
    data = bytes(v ^ offsets[i % 8] for i, v in enumerate(encrypted))
    pos = 1
    keys = []
    # data[0] 是条目数，随后重复“变长长度 + 原始字节”。keys 不全是密钥，
    # 还包括时间、名称、标志和索引。不能统一转成字符串或统一当作 AES key。
    for _ in range(data[0]):
        n, pos = read_length(data, pos)
        keys.append(data[pos : pos + n])
        pos += n
    if pos != len(data) or len(keys) != 45:
        raise ValueError("动态密钥表长度不符。")
    if len(keys[16]) != 16 or len(keys[17]) != 16:
        raise ValueError("动态 AES 密钥长度不符。")
    string = lambda n: keys[n].decode()
    # 当前构建的重要槽位：
    # 2：动态字节字段（前 16 字节参与异或，完整字段进入外层封装）；
    # 7：以分号分隔的名称配置；16：外层 AES key，同时用于解开槽位 22；
    # 17：内层 AES key；19：动态整数字段；21：服务端时间；
    # 22：带 IV 的加密字段；24：单字节标志；29..32：四字节映射的名称；
    # 33/34：计算代码指纹时使用的包装函数索引/主函数抽样区间索引。

    # 二、计算当次 uid。它与 cp3 不同：cp3 用于 cd 解码，uid 进入 Cookie。
    # 主函数区间均分为约 100 份，按配置挑一份；另挑一个生成的包装函数，
    # 分别求 CRC 后异或取低 16 位。格式化生成的 JS 会破坏这一计算。
    coder = conf.coder
    main = coder.code[slice(*coder.main_index)]
    chunk = len(main) // 100
    idx = int(string(34))
    uid = (
        crc(coder.sort[int(string(33))]["code"])
        ^ crc(main[chunk * idx : chunk * (idx + 1)])
    ) & 65535
    # 下面的固定表来自当前构建的常量选择任务。配置中的名称会随 nsd 改变，
    # 因此先把“动态名称 -> 固定字节”对上，再按 keys[29..32] 取四个字节。
    values = [
        103,
        0,
        102,
        203,
        224,
        181,
        108,
        240,
        101,
        126,
        103,
        11,
        102,
        203,
        225,
        181,
        208,
        180,
        100,
        127,
    ]
    fixed = None
    for task in conf.root.walk():
        # 用树深度、参数槽数、指令长度和子任务数识别当前构建中的目标任务；
        # 不是通过会变化的混淆函数名寻找。版本变更后该结构也可能改变。
        if task.shape() != (2, 5, 0, 140, 3, 20):
            continue
        mapping = {
            coder.names[task.code[i * 7 + 6]]: value for i, value in enumerate(values)
        }
        if all(string(k) in mapping for k in range(29, 33)):
            fixed = bytes(mapping[string(k)] for k in range(29, 33))
            break
    if fixed is None:
        raise ValueError("Fixed field task not found")
    # 三、组装 TLV 明文。时间、随机数与 uid 都重新计算；指纹中另有固定项。
    now = time.time()
    run_time = int(now)
    # 兼容配置模拟启动于当前时间前一秒，不是读取本机系统启动时间。
    start_time = run_time - 1
    server_time = int(string(21))
    draws = [random.random() for _ in range(98)]
    # 还原“取 98 次随机数的均值、方差并舍入”的特征字段。
    avg = sum(draws) / 98
    variance = sum((v - avg) ** 2 for v in draws) / 98
    # 标签 3：UA 的 CRC、平台、计时兼容值、随机统计、尺寸和路径 CRC。
    # 1800、768/1024 和若干位字段采用已验证的固定配置，不是真实硬件探测。
    # 零字段按当前布局保留；尚未逐位确认的语义不在这里强行命名。
    fp = (
        bytes([1, 0, 33, 128])
        + b4(crc(UA))
        + bytes([8])
        + b"MacIntel"
        + b4(1800)
        + bytes([int(avg * 100 + 0.5), int(variance * 100 + 0.5), 0, 0])
        + b4(16777216)
        + b4(0)
        + b2(768)
        + b2(1024)
        + b2(768)
        + b2(1024)
        + bytes(8)
        + b4(0)
        + b4(0)
        + b4(crc(urlsplit(url).path.upper()))
        + b4(0)
        + bytes(8)
    )
    # 标签 10：服务端时间、动态配置整数、20 位随机数、毫秒时钟及域名。
    # b4 会保留毫秒时钟的低 32 位；域名前也使用协议的变长长度编码。
    clock = (
        bytes([3, 13])
        + b4(server_time + run_time - start_time)
        + b4(int(string(19)))
        + b4(secrets.randbits(20))
        + b4(int(now * 1000))
        + bytes([int(string(24))])
        + length(len(urlsplit(url).hostname))
        + urlsplit(url).hostname.encode()
    )
    base = pack_fields(
        [
            (3, fp),
            (10, clock),
            # 标签 7：标志、本站格式常量、当次代码指纹。
            (7, b4(16777216) + b4(0) + b2(CUSTOMER_FLAG) + b2(uid)),
            (0, b"\0"),
            (
                6,
                # 槽位 22 先用自定义字符表解码，再用 key[16] 解开。
                # decrypt_cbc 未传 IV 时，会从输入头部取出其自带的 16 字节 IV。
                bytes([1, 0, 1, 0, 1, 1])
                + decrypt_cbc(bytes(decode64(string(22), alphabet)), keys[16])
                + bytes(2),
            ),
            # 标签 4、16 是当前样本验证过的兼容位。保留原字节布局，
            # 不把它们描述成已完整还原的真实 GPU/浏览器特征。
            (4, bytes(11) + bytes([192, 255, 255, 3])),
            (16, bytes([0, 1, 5, 44, 44, 44, 44, 44])),
            (2, fixed),
            (9, bytes([8, 0])),
            (13, b"\0"),
        ]
    )
    # 四、内层加密。Huffman 是协议约定的固定树，不是 gzip/zlib 压缩。
    # 只异或压缩结果的前 16 字节，之后使用 key[17]、全零 IV 做 AES-CBC。
    # encrypt_cbc 内部执行 PKCS#7 填充，16 字节对齐也要追加完整填充块。
    compressed = bytearray(compress(base))
    for i in range(16):
        compressed[i] ^= keys[2][i]
    inner = encrypt_cbc(compressed, keys[17], bytes(16))
    message = (
        # 外层待校验消息：格式字节 2 | 长度 8 | 两个四字节时间
        #                  | 动态字段长度及内容 | 内层密文长度及内容。
        # 所有 length() 都是本协议的变长整数，不是十进制文本长度。
        bytes([2])
        + length(8)
        + b4(server_time)
        + b4(start_time)
        + length(len(keys[2]))
        + keys[2]
        + length(len(inner))
        + inner
    )
    # 五、外层加密。CRC 计算范围仅为 message，四字节大端 CRC 放在其前。
    # 外层使用 key[16] 和新随机 IV；发送数据头部保留 IV 供解密方读取。
    clear = b4(crc(message)) + message
    iv = secrets.token_bytes(16)
    encrypted = iv + encrypt_cbc(clear, keys[16], iv)
    table = str.maketrans(
        "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/", alphabet
    )
    # 六、标准 Base64 -> 去掉 = -> 换成脚本字母表 -> 加格式前缀。
    # 只改变字母表，不改变前面加密所得的字节序列。
    value = FORMAT_PREFIX + base64.b64encode(encrypted).decode().rstrip("=").translate(
        table
    )
    return (
        # 名称前缀从当前配置取出；T 是 NMPA 当前构建的客户端 Cookie 后缀。
        string(7).split(";")[5] + "T",
        value,
        {
            "uid": uid,
            "cp3": coder.cp3,
            "base_length": len(base),
            "cookie_length": len(value),
        },
    )
