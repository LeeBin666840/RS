"""海关构建新增的两层字段掩码；不是 AES，也不是安全随机数生成器。

配置槽 47 给本轮 seed。原站写入器先填充 LCG 字节流，写字段时执行 ^=，
所以还原结果等价于“明文字节 XOR 初始掩码”，不能把写入操作直接改为赋值。
每个字段使用 seed + tag + 1，整个 TLV 外面再使用 seed 掩码一次。
"""

from .codegen import RNG
from .crypto import fields, pack_fields


def xor_mask(data, seed):
    """LCG 每次输出一个 32 位整数，按小端拆为四字节后依次异或。

    注意小端顺序：这与配置任务修正所用的四字节大端掩码不是同一层。
    输入长度不足四字节时只消费需要的前缀；每次调用都从该 seed 重新开始。
    """
    rng = RNG(seed)
    result = bytearray()
    for start in range(0, len(data), 4):
        mask = rng().to_bytes(4, "little")
        result.extend(v ^ mask[i] for i, v in enumerate(data[start : start + 4]))
    return bytes(result)


def pack_masked_fields(parts, seed):
    """先掩码每个 V，保留标签/长度，再对完整 T|L|V 字节流掩码。"""
    inner = [(tag, xor_mask(value, seed + tag + 1)) for tag, value in parts]
    return xor_mask(pack_fields(inner), seed)


def unpack_masked_fields(data, seed):
    """供对照分析/测试使用：先解整体，再拆 TLV，最后按标签解每个字段。"""
    return [
        (tag, xor_mask(value, seed + tag + 1))
        for tag, value in fields(xor_mask(data, seed))
    ]
