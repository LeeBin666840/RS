"""本站 Cookie 计算总入口：把当前挑战的动态参数变成可发送的 P Cookie。

建议先通读 make_cookie，再进入 configuration.py 查看配置如何解码。
计算链：nsd/cd -> 动态配置表 -> 代码指纹与 TLV -> 两层 LCG 掩码 -> 可选 Huffman -> 异或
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
from .crypto import read_length, length, compress, encrypt_cbc, decrypt_cbc
from .masking import pack_masked_fields

# 资源编号、字段布局与 debugger 插入规则都与这个脚本构建对应。
# 先检查摘要，再按已知布局解析；不能因为站点升级就直接删掉此限制。
SUPPORTED_SCRIPT_SHA256 = (
    "b4c63bf1ed6de755a4460102ee16fdb41a954c1dbba1521ff6af79d42717c1a1"
)
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
# 从解码后的深圳大学总医院参考字段还原：标签 7 的格式常量为 0x0E0F，不是旧站的 0x0A0A。
# 它不是缓存 Cookie 或当次密钥；0x0E0F 不能从全局资源中随便找一个数字代替。
# FORMAT_PREFIX 只是编码格式前缀，不能据此推断瑞数官方产品的代数。
CUSTOMER_FLAG = 3599
FORMAT_PREFIX = "a"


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
    # 还包括时间、名称、标志和索引。本构建为 51 项，其中槽 47 是 LCG 掩码种子。
    # 不能统一转成字符串或统一当作 AES key，也不能复用上一会话的槽 47。
    for _ in range(data[0]):
        n, pos = read_length(data, pos)
        keys.append(data[pos : pos + n])
        pos += n
    if pos != len(data) or len(keys) != 51:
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
    # 三、组装本构建的紧凑字段。整体仍是 TLV，但字段长度/布局与兰大、NMPA 不同。
    # 后面还要进行“字段内 + 整体”两层 LCG 掩码，不能直接加密裸 TLV。
    now = time.time()
    run_time = int(now)
    # 兼容配置模拟启动于当前时间前一秒，不是读取本机系统启动时间。
    start_time = run_time - 1
    server_time = int(string(21))
    mask_seed = int(string(47))
    draws = [random.random() for _ in range(98)]
    # 还原“取 98 次随机数的均值、方差并舍入”的特征字段。
    avg = sum(draws) / 98
    variance = sum((v - avg) ** 2 for v in draws) / 98
    # 标签 3 共 55 字节：UA CRC、平台、耗时兼容值、随机统计、尺寸、路径 CRC。
    # 末尾新增“空记录长度 + 12 字节能力位 + 两字节标志”。能力位是对照原站
    # 得到的兼容指纹配置；不冒充真实设备探测，未逐位确认的语义不强行命名。
    fp = (
        bytes([1, 0, 33, 128])
        + b4(crc(UA))
        + bytes([8])
        + b"MacIntel"
        + b4(1800)
        + bytes([int(avg * 100 + 0.5), int(variance * 100 + 0.5)])
        + b2(768)
        + b2(1024)
        + b2(768)
        + b2(1024)
        + b4(crc(urlsplit(url).path.upper()))
        + b4(0)
        + length(0)
        + length(12)
        + bytes.fromhex("5114323092930a3e49c23423")
        + b2(89)
    )
    # 标签 10 在本站只有 19 字节，没有域名字段或旧版毫秒时钟。
    # 1 是当前记录标志，13 是本次参考运行稳定输出的计数兼容值；时间和配置
    # 整数来自当前挑战，52 位随机整数每次生成，用八字节大端承载。
    clock = (
        bytes([1, 13])
        + b4(server_time)
        + b4(int(string(19)))
        + secrets.randbits(52).to_bytes(8, "big")
        + bytes([int(string(24))])
    )
    # 本栏目提供槽 22 的会话动态字段；保留空值分支以明确处理八字节空记录，
    # 不能把空串送入 AES 当作带 IV 的密文；非空值仍须通过真实解密和长度校验。
    token = (
        decrypt_cbc(bytes(decode64(string(22), alphabet)), keys[16])
        if keys[22]
        else bytes(8)
    )
    if len(token) != 8:
        raise ValueError("动态会话字段长度不符。")
    base = pack_masked_fields(
        [
            (3, fp),
            (10, clock),
            # 标签 7：标志、本站格式常量、当次代码指纹。
            (7, b4(0) + b2(CUSTOMER_FLAG) + b2(uid)),
            (0, b"\0"),
            (
                6,
                # 槽位 22 先用自定义字符表解码，再用 key[16] 解开。
                # decrypt_cbc 未传 IV 时，会从输入头部取出其自带的 16 字节 IV。
                # 本站实测能力前缀 01 00 01 00 01 01，不沿用海关的全零中间位。
                bytes([1, 0, 1, 0, 1, 1]) + token + bytes(2),
            ),
            # 标签 4、16 是当前样本验证过的兼容位。保留原字节布局，
            # 不把它们描述成已完整还原的真实 GPU/浏览器特征。
            (4, bytes(11) + length(65535) + length(3)),
            (16, length(4) + bytes(4) + bytes([1]) + length(5) + bytes([44] * 5)),
            (2, fixed),
            (9, bytes([8, 0])),
            (13, b"\0"),
        ],
        mask_seed,
    )
    # 本构建各标签长度：3=55、10=19、7=8、0=1、6=16、4=15、16=12、2=4、9=2、13=1。
    # 加上 TLV 标签/长度后共 153 字节。字段/整包掩码都不会改变长度。
    # 四、可选压缩与内层加密。Huffman 仅在能缩短数据时采用；因为前面做过
    # 两层掩码，压缩通常更长。标志 4 表示本构建的掩码数据，压缩时再置位 2。
    # 先前把所有输入都当作 Huffman 流会得到乱码；应先依据封装标志判断。
    # 选定数据只异或前 16 字节，再用 key[17]、零 IV 做 AES-CBC。
    # encrypt_cbc 内部执行 PKCS#7 填充，16 字节对齐也要追加完整填充块。
    candidate = compress(base)
    flags = 4 | (2 if len(candidate) < len(base) else 0)
    compressed = bytearray(candidate if flags & 2 else base)
    for i in range(16):
        compressed[i] ^= keys[2][i]
    inner = encrypt_cbc(compressed, keys[17], bytes(16))
    message = (
        # 外层待校验消息：格式标志 4（压缩时为 6）| 长度 8 | 两个四字节时间
        #                  | 动态字段长度及内容 | 内层密文长度及内容。
        # 所有 length() 都是本协议的变长整数，不是十进制文本长度。
        bytes([flags])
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
        # 名称前缀从当前配置取出；P 是当前构建的客户端 Cookie 后缀。
        string(7).split(";")[5] + "P",
        value,
        {
            "uid": uid,
            "cp3": coder.cp3,
            "base_length": len(base),
            "cookie_length": len(value),
            "envelope_flags": flags,
            "compressed": bool(flags & 2),
        },
    )
