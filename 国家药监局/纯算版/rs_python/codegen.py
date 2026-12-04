"""复现外层生成器：静态模板 + nsd -> 本次动态源码、任务树文本和 cp3。

动态源码在这里是“参与校验的原样字符串”，不是交给 Node 执行的程序。
空格、换行、debugger 和函数顺序都影响 cp3/uid，不能格式化生成结果。
部分逻辑移植自 pysunday/rs-reverse（BSD-3-Clause），归属见 THIRD_PARTY_NOTICES.md。
"""

import re


def unescape_js(text):
    """解开当前脚本使用的 JS 字符串转义，保留其真实字符以计算字符校验。"""
    escapes = {
        "n": "\n",
        "r": "\r",
        "t": "\t",
        "b": "\b",
        "f": "\f",
        "v": "\v",
        "0": "\0",
    }

    def replace(match):
        s = match[1]
        if s.startswith("u") and len(s) == 5:
            return chr(int(s[1:], 16))
        if s.startswith("x") and len(s) == 3:
            return chr(int(s[1:], 16))
        return escapes.get(s, s)

    return re.sub(r"\\(u[0-9a-fA-F]{4}|x[0-9a-fA-F]{2}|.)", replace, text)


def static_config(source):
    """从当前构建的双引号字面量中，按长度取出四张固定用途的静态表。

    globalText1/2 为代码生成模板；cp0 为字符串表；cp2 为数字表。
    “最长四项”的顺序只对已通过摘要校验的构建成立，不是通用 JS 分析方法。
    """
    strings = [unescape_js(s[1:-1]) for s in re.findall(r'"(?:\\.|[^"\\])*"', source)]
    values = sorted(strings, key=len, reverse=True)[:4]
    return dict(zip(["globalText1", "cp0", "cp2", "globalText2"], values))


class RNG:
    """与外层生成器一致的确定性递推；用途是重现排列，不是生成安全随机数。"""

    def __init__(self, seed):
        self.seed = seed

    def __call__(self):
        self.seed = 15679 * (self.seed & 65535) + 2531011
        return self.seed


def shuffle(values, rng):
    """严格按原脚本的边界洗牌，返回副本，避免改动共享模板。

    特别注意 rng() % end 的候选下标不包括 end；不要“修正”为 % (end+1)。
    即使另一种写法更像标准洗牌，也会使名称及后续代码校验值全部变化。
    """
    values = list(values)
    for end in range(len(values) - 1, 0, -1):
        index = rng() % end
        values[end], values[index] = values[index], values[end]
    return values


class Reader:
    """以字符码为单位读取静态模板/任务文本，并维护当前位置。"""

    def __init__(self, text):
        self.text = text
        self.pos = 0

    def code(self):
        """读一个字符的数值并前进一步；这些文本本身承担二进制容器的作用。"""
        result = ord(self.text[self.pos])
        self.pos += 1
        return result

    def line(self, size):
        result = self.text[self.pos : self.pos + size]
        self.pos += size
        return result

    def array(self):
        """先读一个字符表示的长度，再读取对应数量的字符码。"""
        return list(map(ord, self.line(self.code())))


class Coder:
    """还原代码生成规则，而不是执行完整的站点校验逻辑。

    names 是 nsd 排列后的标识符表，keycodes 是源码片段表；
    fragments 最终原样连接为 code，sort/main_index 用于 solver.py 计算 uid。
    """

    def __init__(self, source, nsd, has_debug=False):
        self.config = static_config(source)
        # 从当前构建的初始化调用读取名称数目，再生成 _$xx 候选名称。
        count = int(
            re.search(
                r"_\$[\$_A-Za-z0-9]{2}=_\$[\$_A-Za-z0-9]{2}\(0,([0-9]+),_\$[\$_A-Za-z0-9]{2}\(",
                source,
            )[1]
        )
        chars = "_$abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
        names = ["_$" + a + b for a in chars for b in chars][:count]
        # 名称洗牌与后续代码布局各自从同一个 nsd 新建递推器，不能共用状态。
        self.names = shuffle(names, RNG(nsd))
        self.rng = RNG(nsd)
        self.keycodes = []
        self.fragments = []
        self.aebi = []
        self.sort = []
        self.main_index = []
        self.nsd = nsd
        self.has_debug = has_debug

    def append(self, *parts):
        """按原生成器 join 的语义追加片段；None 对应空字符串。"""
        self.fragments.extend("" if p is None else str(p) for p in parts)

    def mate(self, key):
        """把生成器内部的逻辑槽名映射为本次实际的混淆标识符。"""
        return self.names[self.m[key]] if self.m[key] < len(self.names) else ""

    def setmate(self, *keys):
        for key in keys:
            self.m[key] = self.reader.code()

    def size(self):
        return sum(map(len, self.fragments))

    def expand(self, indices):
        """交替取源码片段与名称：片段0 + 名称0 + ... + 最后一段源码。"""
        result = []
        for i in range(0, len(indices) - 1, 2):
            result.extend((self.keycodes[indices[i]], self.names[indices[i + 1]]))
        result.append(self.keycodes[indices[-1]])
        return "".join(result)

    def assign(self, index):
        """输出一个条件分支的代码，按相同递推位置插入 debugger。"""
        if self.has_debug:
            self.debug_left -= 1
            if self.debug_left <= 0:
                self.debug_left = self.debug_rng() % 10 + 10
                self.append("debugger;")
        self.append(self.expand(self.blocks[index]))

    def conditional(self, start, end):
        """把操作编号区间展开成与原脚本一致的 if/else 分派树。

        虽然改写成 switch 也可能执行等价，但源码字符串不同就无法得到相同校验。
        """
        diff = end - start
        if diff == 0:
            return
        if diff == 1:
            self.assign(start)
            return
        label = "if("
        if diff <= 4:
            for index in range(start, end - 1):
                self.append(label, self.mate("_$cu"), "===", index, "){")
                self.assign(index)
                label = "}else if("
            self.append("}else{")
            self.assign(end - 1)
            self.append("}")
        else:
            limits = [4, 16, 64, 256, 1024, 4096, 16384, 65536]
            step = limits[next(i for i, v in enumerate(limits) if diff <= v) - 1]
            while start + step < end:
                self.append(label, self.mate("_$cu"), "<", start + step, "){")
                self.conditional(start, start + step)
                label = "}else if("
                start += step
            self.append("}else{")
            self.conditional(start, end)
            self.append("}")

    def section(self, current):
        """读取一段模板：形参/局部变量、包装函数、指令表及分派函数体。"""
        # 换行数也是 nsd 的确定性结果；此处不能用“美化代码”的换行方式替代。
        self.append("\n" * (self.rng() % 5))
        self.setmate("_$ku", "_$$6", "_$b$", "_$$q", "_$jw", "_$$g", "_$cu", "_$aw")
        params = self.reader.array()
        variables = self.reader.array()
        pairs = self.reader.array()
        pairs = shuffle(list(zip(pairs[::2], pairs[1::2])), self.rng)
        self.setmate("_$bf")
        aebi = self.reader.array()
        self.aebi.append(aebi)
        self.setmate("_$e4")
        functions = shuffle(
            [self.reader.array() for _ in range(self.m["_$e4"])], self.rng
        )
        self.setmate("_$$c")
        self.blocks = [self.reader.array() for _ in range(self.m["_$$c"])]
        if current:
            if not self.main_index:
                self.main_index.append(self.size())
            self.append("function ", self.mate("_$jw"), "(", self.mate("_$$6"))
            for value in params:
                self.append(",", self.names[value])
            self.append("){")
        else:
            self.append(
                "(function(",
                self.mate("G_$dK"),
                ",",
                self.mate("G_$kv"),
                "){var ",
                self.mate("_$$6"),
                "=0;",
            )
        # 包装函数会把自己的入口编号压入参数数组，再调用分派器。
        # 它们的原样源码和相对顺序将参与 uid 的函数片段校验。
        functions_map = {}
        for key, start in pairs:
            value = "".join(
                map(
                    str,
                    [
                        "function ",
                        self.names[key],
                        "(){var ",
                        self.mate("_$$q"),
                        "=[",
                        start,
                        "];Array.prototype.push.apply(",
                        self.mate("_$$q"),
                        ",arguments);return ",
                        self.mate("_$$g"),
                        ".apply(this,",
                        self.mate("_$$q"),
                        ");}",
                    ],
                )
            )
            self.append(value)
            functions_map[self.names[key]] = value
        for function in functions:
            self.append(self.expand(function))
        if variables:
            for i, value in enumerate(variables):
                self.append("," if i else "var ", self.names[value])
            self.append(";")
        self.append(
            "var ",
            self.mate("_$b$"),
            ",",
            self.mate("_$cu"),
            ",",
            self.mate("_$ku"),
            "=",
            self.mate("_$$6"),
            ",",
            self.mate("_$aw"),
            "=",
            self.mate("G_$kv"),
            "[",
            current,
            "];",
        )
        self.append(
            "while(1){",
            self.mate("_$cu"),
            "=",
            self.mate("_$aw"),
            "[",
            self.mate("_$ku"),
            "++];",
        )
        self.append("if(", self.mate("_$cu"), "<", self.m["_$bf"], "){")
        # 从 aebi 入口顺序中还原包装函数排序。保留原生成文本，不重命名变量。
        if current in (1, 2, 3, 4):
            try:

                def name(index):
                    block = self.blocks[index]
                    if len(block) != 5:
                        raise ValueError()
                    result = self.names[block[3]]
                    if result not in functions_map:
                        raise ValueError()
                    return result

                start = 0
                length = len(pairs)
                if current == 1:
                    for text in self.keycodes:
                        match = re.fullmatch(r"\((\d+)\);", text)
                        if not match:
                            continue
                        n = int(match[1])
                        if n + length > len(aebi):
                            continue
                        try:
                            [name(idx) for idx in aebi[n : n + length]]
                        except (ValueError, IndexError):
                            continue
                        start = n
                self.sort.extend(
                    {
                        "name": name(idx),
                        "current": current,
                        "code": functions_map[name(idx)],
                    }
                    for idx in aebi[start : start + length]
                )
            except (ValueError, IndexError):
                pass
        if self.has_debug:
            self.debug_rng = RNG(self.nsd)
            self.debug_left = self.debug_rng() % 10 + 10
        self.conditional(0, self.m["_$bf"])
        self.append("}else ", ";", "}")

    def run(self):
        """顺序消费两段模板，得到 code/r2mka/sort/main_index/cp3。"""
        self.reader = Reader(self.config["globalText1"])
        self.m = {}
        self.setmate("G_$e4", "G_$$c", "G_$dK", "G_$kv", "G_$cR", "UNSET")
        # 模板中的长段长度由两个字符码组合，乘数是协议的 55295，不是 65536。
        self.keycodes.extend(
            self.reader.line(self.reader.code() * 55295 + self.reader.code()).split(
                chr(257)
            )
        )
        self.setmate("UNSET")
        block = self.reader.line(self.reader.code() * 55295 + self.reader.code())
        self.keycodes.append(block)
        # 这段字面量包含序列化任务树，稍后 configuration.py 将递归拆解。
        self.r2mka = unescape_js(block[block.index('"') + 1 : block.rindex('"')])
        self.setmate("G_code_num")
        count = self.m["G_code_num"]
        for current in range(count):
            self.section(current)
        self.append("}" * (11 - count))
        self.main_index.append(self.size())
        self.reader = Reader(self.config["globalText2"])
        self.m = {}
        self.setmate("G_$ht")
        codes = self.reader.line(self.reader.code()).split(chr(257))
        indices = self.reader.array()
        out = []
        for i in range(0, len(indices) - 1, 2):
            out.extend((codes[indices[i]], self.names[indices[i + 1]]))
        out.append(codes[indices[-1]])
        self.append("".join(out), "})(", "$_ts", ".scj,", "$_ts", ".aebi);")
        self.code = "".join(self.fragments)
        # cp3：从下标 0 开始每隔 100 字符取一个字符码再求和。
        # 它用于解 cd 的任务区，不要和 solver.py 里 CRC 异或产生的 uid 混用。
        self.cp3 = sum(ord(self.code[i]) for i in range(0, len(self.code), 100))
        return self
