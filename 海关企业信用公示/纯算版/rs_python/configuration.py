"""配置解码层：静态表 + nsd + cd -> 当次密钥和字段所需的异或偏移。

原始 cd 不是可以直接 json.loads 的配置，而是“任务区 + 掩码后的配置区”。
本模块只运行解开配置所必需的 VMP 运算，不模拟浏览器，也不执行整页业务 JS。
原始混淆名称保留在 AST 中，通过父作用域的位置关系绑定到 Python 实现。
"""

import sys, math, re
from .codegen import Reader, Coder, RNG
from .vm import Env, Engine, Function, U


def decode_cp(text):
    """解开 cp0/cp2 静态字符串：首字符给位移量，末尾按反引号分项。

    两段可打印字符区间各自回绕，其他字符不移动。这里不是普通 Base64。
    cp0 的结果仍为字符串；cp2 在 Configuration 初始化时另转为数字。
    """
    delta = ord(text[0]) - 97
    out = []
    for c in map(ord, text[1:]):
        if 40 <= c < 92:
            c += delta
            if c >= 92:
                c -= 52
        elif 97 <= c < 127:
            c += delta
            if c >= 127:
                c -= 30
        out.append(chr(c))
    return "".join(out).split("`")


def decode64(text, alphabet):
    """用脚本提供的字母表还原字节；每 4 个六位数最多生成 3 字节。

    对尾部不足 4 字符的分组按已有位数读取，不要求标准 Base64 的 = 填充。
    """
    values = [alphabet.index(c) for c in text]
    out = []
    for i in range(0, len(values), 4):
        v = values[i : i + 4]
        if len(v) > 1:
            out.append(((v[0] << 2) | (v[1] >> 4)) & 255)
        if len(v) > 2:
            out.append((((v[1] & 15) << 4) | (v[2] >> 2)) & 255)
        if len(v) > 3:
            out.append((((v[2] & 3) << 6) | v[3]) & 255)
    return out


def parse_cp2_number(text):
    """数值池为十进制文本；海关还使用 1e-09 等科学计数法，不能全部 int()。"""
    return float(text) if "." in text or "e" in text.lower() else int(text)


class Task:
    """r2mKa 序列化任务树的一个节点。

    lens/reset 对应原解释器的槽数与重置标志；code 是指令序列。
    one 的前两项保留给上下文，因此遍历子任务从下标 2 开始；two 为另一组子任务。
    此处不是一个完整浏览器 VM，元数据也用于识别我们要运行的那段配置任务。
    """

    def __init__(self, lens, reset, code, one, two, depth, parent=None):
        self.lens = lens
        self.reset = reset
        self.code = code
        self.one = one
        self.two = two
        self.parent = parent
        self.depth = depth
        for child in one[2:] + two:
            child.parent = self

    def walk(self):
        yield self
        for child in self.one[2:] + self.two:
            yield from child.walk()

    def shape(self):
        """返回结构指纹，用于避开每次都会变化的混淆函数名。"""
        return (
            self.depth,
            self.lens,
            self.reset,
            len(self.code),
            len(self.one) - 2,
            len(self.two),
        )


def parse_tasks(text):
    """按“槽数、重置标志、长度前缀指令串、两组子树”递归读取任务树。"""
    reader = Reader(text)
    # 跳过 r2mKa 与版本标志，共 6 字符。下面两段为前置字符串池，
    # 两个单字符为原始资源位置描述；本实现随后自行装配最小调用帧。
    reader.pos = 6
    reader.line(reader.code())
    reader.line(reader.code())
    reader.code()
    reader.code()

    def read(depth):
        lens = reader.code()
        reset = reader.code()
        code = reader.array()
        one = [U, U] + [read(depth + 1) for _ in range(reader.code())]
        two = [read(depth + 1) for _ in range(reader.code())]
        return Task(lens, reset, code, one, two, depth)

    return read(0)


def vm_ast(code):
    """解析动态源码，按函数结构定位其字节码解释循环与父作用域。

    esprima 只生成 AST；真正用到的运算由 vm.py 的 Python 求值器执行。
    当前定位规则依赖已锁定的脚本构建，不是适配所有 JS 虚拟机的通用规则。
    """
    import esprima

    # 原代码的条件分支嵌套很深，AST 遍历也因此需要较高的递归上限。
    sys.setrecursionlimit(10000)
    ast = esprima.parseScript(code, {"range": True}).toDict()

    def find(n, parents=()):
        if isinstance(n, list):
            for child in n:
                result = find(child, parents)
                if result:
                    return result
        elif isinstance(n, dict):
            if n.get("type") in ("FunctionDeclaration", "FunctionExpression"):
                body = n["body"]["body"]
                if (
                    # 4 个形参、5 段函数体、第三段为 for、末段为帮助函数，
                    # 共同识别当前版本的主解释循环，避免仅按函数名匹配。
                    len(n["params"]) == 4
                    and len(body) == 5
                    and body[2]["type"] == "ForStatement"
                    and body[4]["type"] == "FunctionDeclaration"
                ):
                    return n, parents
                parents = (*parents, n)
            for k, v in n.items():
                if k != "range":
                    result = find(v, parents)
                    if result:
                        return result

    return find(ast)


class Root:
    """配置任务可访问的根资源：子任务函数及当前构建的常量槽。"""

    def __init__(self, root, config):
        self.root = root
        self.config = config
        self.const = {}
        self.accesses = []

    def jsget(self, key):
        self.accesses.append(key)
        if isinstance(key, (int, float)):
            if 2 <= key < len(self.root.one):
                # 原 JS 中的函数引用，转换为调用对应 Task 的 Python 闭包。
                return lambda *args: self.config.run(
                    self.root.one[int(key)], list(args), self
                )
            if key not in self.const:
                # 当前配置任务会读取一组相邻常量槽。这里沿用其最小兼容映射，
                # 并非为任意资源编号提供默认结果；仅与已锁定构建配套使用。
                self.const.update({key: 3, key + 1: 51, key + 2: 153})
            return self.const[key]
        raise KeyError(key)


class Global:
    """只暴露海关配置任务需要的资源，不提供 window/document。

    当前构建：76 为数字表，21 与 59 均为 abs。不同种子的配置任务可能走到
    不同 abs 引用；这些编号经过运行时对照确认，未知编号仍直接报错。
    """

    def __init__(self, cp2):
        self.cp2 = cp2
        self.accesses = []

    def jsget(self, key):
        self.accesses.append(key)
        if key in (21, 59):
            # 当前构建将 Math.abs 放在资源 21；不同 nsd 可能走到此分支。
            return abs
        if key == 76:
            return self.cp2
        raise KeyError(f"Unsupported configuration resource {key}")


class Configuration:
    """准备动态代码和任务树，并把解释循环依赖绑定为 Python 对象。"""

    def __init__(self, source, nsd):
        # 海关当前构建未启用额外 debugger 插入。开发期已将生成文本逐字符
        # 与原站生成器对照；若沿用其他站的 True，会改变 cp3 并错误解码 cd。
        self.coder = Coder(source, nsd, False).run()
        self.root = parse_tasks(self.coder.r2mka)
        self.cp2 = [parse_cp2_number(x) for x in decode_cp(self.coder.config["cp2"])]
        self.cp0 = decode_cp(self.coder.config["cp0"])
        self.vm, self.parents = vm_ast(self.coder.code)
        self.engine = Engine()
        # base 是配置解释器的外部作用域，不能与真实浏览器全局环境等同。
        self.base = Env()
        self.root_resource = Root(self.root, self)
        # 从父函数的形参位置找“名称表”和“全局资源”使用的混淆变量名，
        # 让 AST 中的 Identifier 能取到正确 Python 值，而非写死每次的新名字。
        outer = self.parents[-2]
        self.base[outer["params"][4]["name"]] = self.coder.names
        self.base[outer["params"][-1]["name"]] = Global(self.cp2)
        # 同理，从当前构建的父函数初始化语句找到根任务资源的局部别名。
        parent = self.parents[-1]
        loopalias = parent["body"]["body"][3]["expression"]["expressions"][0]["left"][
            "name"
        ]
        self.base[loopalias] = self.root_resource
        init = self.vm["body"]["body"][1]["expression"]["expressions"]
        # VM 内部有数组池：申请一个栈数组、结束时归还。
        # Python 这里申请普通列表，归还操作为空函数，生命周期交给 Python 管理。
        allocator = next(
            e["right"]["callee"] for e in init if e["right"]["type"] == "CallExpression"
        )
        self.base[allocator["object"]["name"]] = {
            allocator["property"]["name"]: lambda: []
        }
        # 同一数组池对象上其他被调用的方法视为释放操作，仅保留调用接口。
        raw = self.coder.code[self.vm["range"][0] : self.vm["range"][1]]
        poolname = allocator["object"]["name"]
        for method in re.findall(re.escape(poolname) + r"\.(_\$[\w$]+)\(", raw):
            self.base[poolname].setdefault(method, lambda *args: None)
        self.taskcodeattr = init[0]["right"]["property"]["name"]
        self.factory = parent["body"]["body"][9]["id"]["name"]
        self.base[self.factory] = lambda task, frames: (
            lambda *args: self.run(task, list(args), self.root_resource)
        )
        self.base["Math"] = {"abs": abs, "floor": math.floor}

    def run(self, task, args, loop=None):
        """为单个配置任务建立最小帧，再由 Python 求值器运行解释器 AST。"""
        # 原解释器约定：frame[0] 是实参，frame[2] 是局部槽，frame[3] 是外层帧；
        # frame[4]/[5] 由返回指令写入标志与结果。本路径只支持当前配置运算。
        resource = loop or self.root_resource
        frame = [U, U, U, U, U, U]
        frame[0] = args
        frame[2] = ["window", args]
        frame[3] = [resource]
        node = {self.taskcodeattr: task.code}
        function = Function(self.vm, self.base, self.engine)
        function(node, 0, len(task.code), frame)
        return frame[5]

    def offset(self, cd, alphabet):
        """解任务区并求出 8 字节偏移，同时返回仍被掩码的配置区。

        cd 解码后的布局：两字节任务区长度 | 任务区 | 配置区。
        任务区先按 cp3 派生字节修正，再替换树中相关 Task 的指令串。
        最后运行指定配置任务，其结果用于 solver.py 对后续配置区循环异或。
        """
        data = decode64(cd, alphabet)
        # 长度采用大端；end 同时也是后续配置区的起点。
        end = 2 + (data[0] << 8 | data[1])
        tasks = data[2:end]
        rng = RNG(self.coder.cp3)
        key = []
        # 递推 4 次，每个结果写四字节，得到 16 字节任务掩码表。
        for _ in range(4):
            key.extend(rng().to_bytes(4, "big"))
        pos = 4
        # 严格复现原循环的步进、模运算和边界：每轮跨 16 个位置，
        # 再根据剩余长度选择本轮要异或的那个字节。不能改成“整段循环 XOR”。
        while pos < len(tasks):
            pos += 16
            remaining = len(tasks) - pos
            if remaining <= 0:
                break
            mod = pos % (16 if remaining > 16 else remaining)
            if pos + mod < len(tasks):
                tasks[pos + mod] ^= key[mod]
        # 第四个字节指定动态记录起点。长度字段往前两个字节处的编号指向根子任务，
        # 当前位给指令长度；更新 code 后跨过记录间的两个控制字节继续。
        pos = tasks[3]
        while pos < len(tasks):
            length = tasks[pos]
            start = pos + 1
            finish = start + length
            index = tasks[pos - 2]
            self.root.one[index].code = tasks[start:finish]
            pos = finish + 2
        # 当前构建的偏移任务：深度 1、4 槽、reset=1、180 条目、无子树。
        # 这也是版本相关结构，不应拿去匹配任意瑞数脚本。
        target = next(t for t in self.root.walk() if t.shape() == (1, 4, 1, 180, 0, 0))
        self.target = target
        return self.run(target, []), data[end:]
