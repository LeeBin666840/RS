"""字节协议辅助：固定 Huffman、PKCS#7/AES-CBC 和 TLV 的变长长度。

这些函数不关心浏览器，也不读取网络；solver.py 决定字段顺序、密钥与 IV。
decompress/fields/decrypt_cbc 也用于离线分析和验证，不能因为主流程较少调用就删除。
"""

from Crypto.Cipher import AES


def tree():
    """构建协议约定的 Huffman 树，节点为 (权重, 左, 右) 或 (权重, 字节)。"""
    # 0 的权重为 45，255 为 6，其余 1..254 都为 1；不是按当次明文统计频率。
    nodes = [(1, i) for i in range(1, 255)] + [(6, 255), (45, 0)]
    while len(nodes) > 1:
        a, b = nodes[:2]
        nodes = nodes[2:]
        node = (a[0] + b[0], a, b)
        # 权重相同时把新节点插在旧节点前。这项顺序影响最终码字，必须保持。
        pos = next((i for i, x in enumerate(nodes) if node[0] <= x[0]), len(nodes))
        nodes.insert(pos, node)
    return nodes[0]


def decompress(data):
    """按同一棵树从高位到低位读取码字；用于压缩往返和样本分析。"""
    root = tree()
    node = root
    result = []
    for byte in data:
        for shift in range(7, -1, -1):
            node = node[2] if byte >> shift & 1 else node[1]
            if len(node) == 2:
                result.append(node[1])
                node = root
    return bytes(result)


def compress(data):
    """将原始字节编码为固定 Huffman 位流，最后按原协议补齐不足一字节的位。"""
    table = {}

    def visit(n, value, bits):
        # 左分支添 0，右分支添 1；叶子保存“码字整数、有效位数”。
        if len(n) == 2:
            table[n[1]] = (value, bits)
        else:
            visit(n[1], value << 1, bits + 1)
            visit(n[2], value << 1 | 1, bits + 1)

    visit(tree(), 0, 0)
    # 补位取第一个长度至少为 8 的码字前缀，不是简单填零。
    # 尾部只补不足 8 位的数量，不会构成这个完整码字。
    pad = next(
        value >> (bits - 8)
        for value, bits in (table[i] for i in range(256))
        if bits >= 8
    )
    output = []
    # acc 暂存尚未写出的位，length 是这些位的有效长度。
    acc = 0
    length = 0
    for byte in data:
        value, bits = table[byte]
        acc = acc << bits | value
        length += bits
        while length >= 8:
            # 每次先输出最高的八位，再保留低位供下一个字节继续拼接。
            output.append(acc >> (length - 8))
            acc &= (1 << (length - 8)) - 1
            length -= 8
    if length:
        output.append(acc << (8 - length) | pad >> length)
    return bytes(output)


def decrypt_cbc(data, key, iv=None):
    """AES-CBC 解密并校验 PKCS#7；未传 iv 时约定输入前 16 字节就是 IV。"""
    if iv is None:
        iv, data = data[:16], data[16:]
    result = AES.new(bytes(key), AES.MODE_CBC, bytes(iv)).decrypt(bytes(data))
    # 必须检查最后 padding 个字节都等于 padding，不能仅按最后一字节切片。
    padding = result[-1]
    if padding not in range(1, 17) or not result.endswith(bytes([padding]) * padding):
        raise ValueError("Bad AES padding")
    return result[:-padding]


def encrypt_cbc(data, key, iv):
    """显式接收密钥与 IV；按 16 字节块进行 PKCS#7 填充后加密。"""
    # 明文恰好对齐也要补 16 个 0x10，便于解密时确定填充边界。
    padding = 16 - len(data) % 16
    return AES.new(bytes(key), AES.MODE_CBC, bytes(iv)).encrypt(
        bytes(data) + bytes([padding]) * padding
    )


def read_length(data, pos):
    """读取本协议变长无符号长度，返回 (数值, 第一个未读取的位置)。

    0xxxxxxx：首字节即数值；10xxxxxx/110xxxxx/1110xxxx：
    首字节低位加后续 1/2/3 字节；11110xxx 分支再读取完整四字节数值。
    这是协议自有编码，不是 protobuf 的低七位 continuation 格式。
    """
    n = data[pos]
    pos += 1
    if n & 128:
        width = (
            1 if n & 192 == 128 else 2 if n & 224 == 192 else 3 if n & 240 == 224 else 4
        )
        mask = [0, 63, 31, 15, 0][width]
        n = ((n & mask) << (8 * width)) | int.from_bytes(
            bytes(data[pos : pos + width]), "big"
        )
        pos += width
    return n, pos


def length(n):
    """写出当前生成路径使用的长度形式：1、2、3 或 4 字节的大端编码。"""
    if n < 128:
        return bytes([n])
    if n < 16384:
        return (n | 32768).to_bytes(2, "big")
    if n < 2097152:
        return (n | 12582912).to_bytes(3, "big")
    return (n | 3758096384).to_bytes(4, "big")


def fields(data, tagged=True):
    """拆解 TLV，主要供分析和测试：T 为一字节标签，L 调用 read_length。"""
    pos = 0
    result = []
    while pos < len(data):
        tag = data[pos] if tagged else len(result)
        pos += 1 if tagged else 0
        size, pos = read_length(data, pos)
        value = data[pos : pos + size]
        pos += size
        result.append((tag, value))
    if pos != len(data):
        raise ValueError("Truncated TLV")
    return result


def pack_fields(parts):
    """将 (标签, 原始字节) 序列拼为 T | L | V，长度计算的是字节数。"""
    return b"".join(
        bytes([tag]) + length(len(value)) + bytes(value) for tag, value in parts
    )
