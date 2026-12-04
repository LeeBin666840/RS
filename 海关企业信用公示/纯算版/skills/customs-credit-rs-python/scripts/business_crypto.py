"""企业查询响应解密，独立于 RS Cookie 的 AES 加密。

前端函数虽然叫 loadAESDecryptStr，实际采用 SM4 轮结构、ECB 和 PKCS#7。
本站修改了部分 S 盒/FK 常量，并交换数据轮替换结果的末两个字节，
且移位采用 JS 有符号 >>，因此不能直接套用标准 SM4。
密钥扩展仍使用原来的字节顺序。
这里用 Python 静态解析本次 menuManger 脚本中的数据表，不运行 JavaScript。
"""

import base64
import hashlib
import json
from dataclasses import dataclass

import esprima

MASK = 0xFFFFFFFF
STANDARD_SBOX = bytes.fromhex(
    "d690e9fecce13db716b614c228fb2c05"
    "2b679a762abe04c3aa44132649860699"
    "9c4250f491ef987a33540b43edcfac62"
    "e4b31ca9c908e89580df94fa758f3fa6"
    "4707a7fcf37317ba83593c19e6854fa8"
    "686b81b27164da8bf8eb0f4b70569d35"
    "1e240e5e6358d1a225227c3b01217887"
    "d40046579fd327524c3602e7a0c4c89e"
    "eabf8ad240c738b5a3f7f2cef96115a1"
    "e0ae5da49b341a55ad933230f58cb1e3"
    "1df6e22e8266ca60c02923ab0d534e6f"
    "d5db3745defd8e2f03ff6a726d6c5b51"
    "8d1baf92bbddbc7f11d95c411f105ad8"
    "0ac13188a5cd7bbd2d74d012b8e5b4b0"
    "8969974a0c96777e65b9f109c56ec684"
    "18f07dec3adc4d2079ee5f3ed7cb3948"
)
STANDARD_FK = (0xA3B1BAC6, 0x56AA3350, 0x677D9197, 0xB27022DC)
STANDARD_CK = tuple(
    int.from_bytes(bytes(((4 * i + j) * 7) & 255 for j in range(4)), "big")
    for i in range(32)
)


class BusinessCryptoError(ValueError):
    """配置表、密文、填充或业务 JSON 不符合已分析的协议。"""


@dataclass(frozen=True)
class CipherProfile:
    sbox: tuple
    fk: tuple
    ck: tuple
    key: bytes
    source_sha256: str = ""
    data_byte_order: tuple = (0, 1, 2, 3)
    arithmetic_rotate: bool = False

    def __post_init__(self):
        if len(self.sbox) != 256 or any(
            type(n) is not int or not 0 <= n <= 255 for n in self.sbox
        ):
            raise BusinessCryptoError("业务 S 盒数据不符")
        if (
            len(self.fk) != 4
            or len(self.ck) != 32
            or any(type(n) is not int or not 0 <= n <= MASK for n in self.fk + self.ck)
        ):
            raise BusinessCryptoError("业务轮常量数据不符")
        if len(self.key) != 16:
            raise BusinessCryptoError("业务密钥不是 16 字节")
        if sorted(self.data_byte_order) != [0, 1, 2, 3]:
            raise BusinessCryptoError("业务数据轮字节顺序不符")
        if type(self.arithmetic_rotate) is not bool:
            raise BusinessCryptoError("业务移位配置不符")
        # 本站 S 盒有重复值，不要求它是标准 SM4 的 256 值排列。

    def to_dict(self):
        return {
            "sbox": list(self.sbox),
            "fk": list(self.fk),
            "ck": list(self.ck),
            "key_hex": self.key.hex(),
            "source_sha256": self.source_sha256,
            "data_byte_order": list(self.data_byte_order),
            "arithmetic_rotate": self.arithmetic_rotate,
        }

    @classmethod
    def from_dict(cls, data):
        return cls(
            tuple(data["sbox"]),
            tuple(data["fk"]),
            tuple(data["ck"]),
            bytes.fromhex(data["key_hex"]),
            data.get("source_sha256", ""),
            tuple(data.get("data_byte_order", (0, 1, 2, 3))),
            data.get("arithmetic_rotate", False),
        )


def _walk(node):
    if isinstance(node, dict):
        yield node
        for key, value in node.items():
            if key != "range":
                yield from _walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from _walk(value)


def extract_profile(source):
    """只提取常量数组和显式函数参数，不 eval 菜单脚本或其反调试逻辑。"""
    if len(source) > 1_000_000:
        raise BusinessCryptoError("业务脚本大小异常，需要重新检查构建")
    try:
        ast = esprima.parseScript(source).toDict()
        nodes = list(_walk(ast))
        arrays = [
            tuple(item["value"] for item in n["elements"])
            for n in nodes
            if n.get("type") == "ArrayExpression"
            and n["elements"]
            and all(
                item
                and item.get("type") == "Literal"
                and type(item.get("value")) is int
                for item in n["elements"]
            )
        ]
        sbox = [a for a in arrays if len(a) == 256 and all(0 <= n <= 255 for n in a)]
        ck = [a for a in arrays if len(a) == 32 and all(0 <= n <= MASK for n in a)]
        fk = [a for a in arrays if len(a) == 4 and all(65535 < n <= MASK for n in a)]
        entry = next(
            n
            for n in nodes
            if n.get("type") == "FunctionDeclaration"
            and n["id"]["name"] == "loadAESDecryptStr"
        )
        keys = [
            call["arguments"][1]["value"].encode("utf-8")
            for call in _walk(entry)
            if call.get("type") == "CallExpression"
            and call["callee"].get("name") == "MuData_KXC"
            and len(call["arguments"]) == 2
            and call["arguments"][1].get("type") == "Literal"
            and isinstance(call["arguments"][1].get("value"), str)
        ]
        # 当前数据分组函数保留了 ulbuf 这个局部/全局临时数组名。只分析该函数
        # 内四个 S 盒赋值，区别于密钥扩展函数里的同类赋值，不执行函数。
        blocks = [
            n
            for n in nodes
            if n.get("type") == "FunctionDeclaration"
            and any(
                x.get("type") == "Identifier" and x.get("name") == "ulbuf"
                for x in _walk(n)
            )
        ]
        orders = set()
        for block in blocks:
            groups = {}
            for n in _walk(block):
                if n.get("type") != "AssignmentExpression":
                    continue
                left, right = n["left"], n["right"]
                if (
                    left["type"] != "MemberExpression"
                    or right["type"] != "CallExpression"
                    or len(right["arguments"]) != 1
                ):
                    continue
                arg = right["arguments"][0]
                if arg["type"] != "MemberExpression":
                    continue
                out_index, in_index = (
                    left["property"].get("value"),
                    arg["property"].get("value"),
                )
                if (
                    type(out_index) is int
                    and type(in_index) is int
                    and 0 <= out_index < 4
                    and 0 <= in_index < 4
                ):
                    group = (
                        left["object"].get("name"),
                        arg["object"].get("name"),
                        right["callee"].get("name"),
                    )
                    groups.setdefault(group, {})[out_index] = in_index
            for group in groups.values():
                if set(group) == {0, 1, 2, 3} and sorted(group.values()) == [
                    0,
                    1,
                    2,
                    3,
                ]:
                    orders.add(tuple(group[i] for i in range(4)))
        rotations = set()
        for func in nodes:
            if func.get("type") != "FunctionDeclaration" or len(func["params"]) != 2:
                continue
            a, b = [p.get("name") for p in func["params"]]
            for n in _walk(func):
                if (
                    n.get("type") == "BinaryExpression"
                    and n.get("operator") in (">>", ">>>")
                    and n["left"].get("name") == a
                ):
                    amount = n["right"]
                    if (
                        amount.get("type") == "BinaryExpression"
                        and amount["operator"] == "-"
                        and amount["left"].get("value") == 32
                        and amount["right"].get("name") == b
                    ):
                        rotations.add(n["operator"] == ">>")
        if not (
            len(sbox)
            == len(ck)
            == len(fk)
            == len(keys)
            == len(orders)
            == len(rotations)
            == 1
        ):
            raise BusinessCryptoError("未能唯一定位本轮业务解密配置")
        return CipherProfile(
            sbox[0],
            fk[0],
            ck[0],
            keys[0],
            hashlib.sha256(source.encode()).hexdigest(),
            next(iter(orders)),
            next(iter(rotations)),
        )
    except (StopIteration, KeyError, TypeError) as exc:
        raise BusinessCryptoError("业务解密脚本结构已改变") from exc


def _rol(value, bits, arithmetic=False):
    # 原站使用 >> 而非 >>>；数值为负时右移会补 1。为逐字节兼容原站，
    # 这里明确复现有符号 32 位语义，不擅自“修复”为标准 SM4 的逻辑右移。
    right = value - (1 << 32) if arithmetic and value & (1 << 31) else value
    return ((value << bits) | (right >> (32 - bits))) & MASK


def _tau(value, sbox, order=(0, 1, 2, 3)):
    shifts = (24, 16, 8, 0)
    return int.from_bytes(bytes(sbox[(value >> shifts[i]) & 255] for i in order), "big")


def round_keys(profile):
    """16 字节主密钥按大端拆成 4 个字，再与 FK 异或得到初始状态。

    每轮先混合后三个状态字、当轮 CK，再进行 S 盒替换和线性变换。
    扩展共 32 个轮密钥；本站的数据轮字节交换不适用于密钥扩展。
    """
    words = [
        int.from_bytes(profile.key[i : i + 4], "big") ^ profile.fk[i // 4]
        for i in range(0, 16, 4)
    ]
    for i in range(32):
        b = _tau(
            words[i + 1] ^ words[i + 2] ^ words[i + 3] ^ profile.ck[i], profile.sbox
        )
        words.append(
            (
                words[i]
                ^ b
                ^ _rol(b, 13, profile.arithmetic_rotate)
                ^ _rol(b, 23, profile.arithmetic_rotate)
            )
            & MASK
        )
    return words[4:]


def crypt_block(block, profile, decrypt=False):
    """32 轮运算，解密只需逆序轮密钥；所有中间字保留低 32 位。"""
    if len(block) != 16:
        raise BusinessCryptoError("业务分组必须恰为 16 字节")
    keys = round_keys(profile)
    if decrypt:
        keys.reverse()
    words = [int.from_bytes(block[i : i + 4], "big") for i in range(0, 16, 4)]
    for i, key in enumerate(keys):
        # T = 线性变换(S盒(X[i+1] ^ X[i+2] ^ X[i+3] ^ rk[i]))；
        # 新状态字 X[i+4] = X[i] ^ T。最后四字按反序输出。
        # 此处使用从本站函数静态提取的字节顺序、移位语义，而非标准默认值。
        b = _tau(
            words[i + 1] ^ words[i + 2] ^ words[i + 3] ^ key,
            profile.sbox,
            profile.data_byte_order,
        )
        words.append(
            (
                words[i]
                ^ b
                ^ _rol(b, 2, profile.arithmetic_rotate)
                ^ _rol(b, 10, profile.arithmetic_rotate)
                ^ _rol(b, 18, profile.arithmetic_rotate)
                ^ _rol(b, 24, profile.arithmetic_rotate)
            )
            & MASK
        )
    return b"".join(word.to_bytes(4, "big") for word in words[-1:-5:-1])


def decrypt_response(ciphertext, profile):
    """JQuery 先将响应解析成 JSON 字符串，再执行 Base64 -> 分组解密 -> UTF-8 JSON。"""
    if isinstance(ciphertext, dict):
        result = ciphertext
    else:
        if not isinstance(ciphertext, str):
            raise BusinessCryptoError("业务响应不是字符串或对象")
        try:
            decoded_json = json.loads(ciphertext)
        except json.JSONDecodeError:
            decoded_json = ciphertext
        if isinstance(decoded_json, dict):
            result = decoded_json
        else:
            try:
                raw = base64.b64decode(decoded_json, validate=True)
            except (ValueError, TypeError) as exc:
                raise BusinessCryptoError("业务响应不是有效的 Base64 密文") from exc
            if not raw or len(raw) % 16:
                raise BusinessCryptoError("业务密文长度不符")
            # ECB 各块独立解密，业务层没有 IV；不要套用 RS Cookie 的 CBC。
            clear = b"".join(
                crypt_block(raw[i : i + 16], profile, True)
                for i in range(0, len(raw), 16)
            )
            padding = clear[-1]
            # PKCS#7 的最后 n 字节必须全等于 n，不能直接 rstrip 删除尾部。
            if not 1 <= padding <= 16 or not clear.endswith(bytes([padding]) * padding):
                raise BusinessCryptoError("业务响应填充不符，需检查当前脚本常量")
            try:
                result = json.loads(clear[:-padding].decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise BusinessCryptoError("业务响应解密后不是有效 JSON") from exc
    if not isinstance(result, dict) or type(result.get("ok")) is not bool:
        raise BusinessCryptoError("业务 JSON 缺少布尔 ok 字段")
    return result
