"""受限的 Python AST 求值器：只覆盖当前配置解码任务需要的语法。

configuration.py 找到原脚本的解释循环 AST，本模块负责让其中的表达式、
栈操作和控制流在 Python 对象上运行。它不提供浏览器环境，也不启动外部 JS 引擎。
这不是完整 ECMAScript 实现：未覆盖的语法、属性和资源应直接报错，不能静默猜值。
"""

import operator


class Undefined:
    """JS undefined 的独立哨兵；Python None 留给 null，避免两者混成一个值。"""

    def __repr__(self):
        return "undefined"


U = Undefined()


def truth(v):
    """处理本任务所需的真值规则；尤其 JS 的空数组/空对象仍为真。

    不能直接对所有值调用 Python bool([])，否则虚拟机的条件分支可能走错。
    当前实现仅覆盖已验证任务的取值范围，不宣称完整实现 JS ToBoolean。
    """
    return (
        False
        if v is U or v is None
        else bool(v)
        if isinstance(v, (str, int, float, bool))
        else True
    )


def number(v):
    """当前运算路径的数值转换：null->0、undefined->NaN、布尔值->0/1。"""
    return (
        0
        if v is None
        else float("nan")
        if v is U
        else int(v)
        if isinstance(v, bool)
        else v
    )


def i32(v):
    """模拟位运算使用的有符号 32 位整数，避免 Python 无限精度影响结果。"""
    try:
        v = int(number(v)) & 0xFFFFFFFF
    except (ValueError, TypeError, OverflowError):
        return 0
    return v - 0x100000000 if v & 0x80000000 else v


class Env(dict):
    """词法作用域：读变量沿 parent 查找，写已有变量回到定义它的作用域。"""

    def __init__(self, parent=None, **values):
        super().__init__(values)
        self.parent = parent

    def getvar(self, key):
        if key in self:
            return self[key]
        if self.parent is not None:
            return self.parent.getvar(key)
        if key == "undefined":
            return U
        raise KeyError("Unknown variable " + key)

    def setvar(self, key, value):
        target = self
        while key not in target and target.parent is not None:
            target = target.parent
        target[key] = value
        return value


def get(obj, key):
    """把 AST 的 obj[key] 映射到配置资源、字典、列表和少量字符串方法。

    jsget 是 configuration.py 的资源接口；下标越界返回 U，不能像 Python
    那样把负下标当成从尾部取值。call/apply 也仅实现当前任务所需的调用形式。
    """
    if hasattr(obj, "jsget"):
        return obj.jsget(key)
    if isinstance(obj, dict):
        return obj.get(key, U)
    if key == "length" and isinstance(obj, (list, str)):
        return len(obj)
    if isinstance(obj, (list, str)) and isinstance(key, (int, float)):
        key = int(key)
        return obj[key] if 0 <= key < len(obj) else U
    if isinstance(obj, list):
        if key == "push":
            return lambda *vs: obj.extend(vs) or len(obj)
        if key == "pop":
            return lambda: obj.pop() if obj else U
        if key == "slice":
            return lambda start=0, end=None: obj[
                int(start) : None if end is None else int(end)
            ]
        if key == "concat":
            return lambda *vs: (
                obj + [x for v in vs for x in (v if isinstance(v, list) else [v])]
            )
    if isinstance(obj, str):
        if key == "charCodeAt":
            return lambda i=0: (
                ord(obj[int(i)]) if 0 <= int(i) < len(obj) else float("nan")
            )
        if key == "charAt":
            return lambda i=0: obj[int(i)] if 0 <= int(i) < len(obj) else ""
        if key == "split":
            return lambda sep: list(obj) if sep == "" else obj.split(sep)
    if callable(obj):
        if key == "apply":
            return lambda this, args: obj(*args)
        if key == "call":
            return lambda this, *args: obj(*args)
    raise TypeError(f"Unsupported property {key!r} on {type(obj).__name__}")


def put(obj, key, value):
    """写对象/数组；数组向后扩展时补 undefined，而非抛出普通越界错误。"""
    if isinstance(obj, list):
        if key == "length":
            obj[int(value) :] = []
            return value
        key = int(key)
        if key >= len(obj):
            obj.extend([U] * (key + 1 - len(obj)))
        if key < 0:
            raise IndexError("Negative JS array key")
    obj[key] = value
    return value


class Return(Exception):
    """用独立异常携带函数返回值；这是控制流，不代表解码失败。"""

    def __init__(self, value):
        self.value = value


class Break(Exception):
    pass


class Continue(Exception):
    pass


class Function:
    """AST 函数闭包：保留定义时的作用域，每次调用新建实参和局部变量槽。"""

    def __init__(self, node, env, engine):
        self.node = node
        self.env = env
        self.engine = engine

    def __call__(self, *args):
        # 当前解释函数将声明集中在函数体顶层，因此先登记函数/var，再执行语句。
        # 缺少的形参填 U；arguments 保存实际传入的全部参数。
        env = Env(self.env)
        for i, p in enumerate(self.node["params"]):
            env[p["name"]] = args[i] if i < len(args) else U
        env["arguments"] = list(args)
        body = self.node["body"]["body"]
        for statement in body:
            if statement["type"] == "FunctionDeclaration":
                env[statement["id"]["name"]] = Function(statement, env, self.engine)
            if statement["type"] == "VariableDeclaration":
                for dec in statement["declarations"]:
                    env[dec["id"]["name"]] = U
        try:
            self.engine.stmt(self.node["body"], env)
        except Return as result:
            return result.value
        return U


class Engine:
    """解释当前配置循环的表达式和语句；expr 与 stmt 是两个主要入口。"""

    def __init__(self):
        self.steps = 0

    def reference(self, node, env):
        """返回一个左值的读/写函数，供赋值及 ++/-- 共用同一套寻址规则。"""
        if node["type"] == "Identifier":
            return (
                lambda: env.getvar(node["name"]),
                lambda v: env.setvar(node["name"], v),
            )
        if node["type"] == "MemberExpression":
            obj = self.expr(node["object"], env)
            key = (
                self.expr(node["property"], env)
                if node["computed"]
                else node["property"]["name"]
            )
            return (lambda: get(obj, key), lambda v: put(obj, key, v))
        raise TypeError("Bad reference " + node["type"])

    def binary(self, op, a, b):
        """本配置任务使用的二元运算，注意对象比较、32 位移位与余数语义。

        这里只覆盖实际使用路径，不包括所有 JS 宽松比较和隐式类型转换。
        """
        if op in ("==", "===", "!=", "!=="):
            eq = (
                (a is b)
                if a is U
                or b is U
                or isinstance(a, (dict, list, Function))
                or isinstance(b, (dict, list, Function))
                else a == b
            )
            return not eq if op in ("!=", "!==") else eq
        if op == "+":
            return (
                str(a) + str(b)
                if isinstance(a, str) or isinstance(b, str)
                else number(a) + number(b)
            )
        if op == "|":
            return i32(i32(a) | i32(b))
        if op == "&":
            return i32(i32(a) & i32(b))
        if op == "^":
            return i32(i32(a) ^ i32(b))
        if op == "<<":
            # JS 的移位量只取低 5 位；结果再截断为有符号 32 位。
            return i32(i32(a) << (i32(b) & 31))
        if op == ">>":
            return i32(a) >> (i32(b) & 31)
        if op == ">>>":
            # 无符号右移先把负数视作 0..2^32-1；Python 的 >> 本身不具备此语义。
            return (i32(a) & 0xFFFFFFFF) >> (i32(b) & 31)
        functions = {
            "-": operator.sub,
            "*": operator.mul,
            "/": operator.truediv,
            "%": lambda x, y: x - int(x / y) * y,
            "<": operator.lt,
            ">": operator.gt,
            "<=": operator.le,
            ">=": operator.ge,
        }
        if op in functions:
            return functions[op](number(a), number(b))
        raise TypeError("Unknown binary " + op)

    def expr(self, n, env):
        """递归计算表达式，返回值可能是数字、对象、可调用闭包或 U。"""
        if n is None:
            return U
        # 计数的是表达式求值次数，不是原 VMP 的指令条数，用于防止意外无限循环。
        self.steps += 1
        if self.steps > 2000000:
            raise RuntimeError("VMP research step limit")
        t = n["type"]
        if t == "Literal":
            return n["value"]
        if t == "Identifier":
            return env.getvar(n["name"])
        if t == "ThisExpression":
            return env.getvar("this")
        if t == "ArrayExpression":
            return [self.expr(x, env) if x else U for x in n["elements"]]
        if t == "ObjectExpression":
            return {
                p["key"].get("name", p["key"].get("value")): self.expr(p["value"], env)
                for p in n["properties"]
            }
        if t == "MemberExpression":
            return self.reference(n, env)[0]()
        if t == "SequenceExpression":
            value = U
            for x in n["expressions"]:
                value = self.expr(x, env)
            return value
        if t == "ConditionalExpression":
            return self.expr(
                n["consequent"] if truth(self.expr(n["test"], env)) else n["alternate"],
                env,
            )
        if t == "LogicalExpression":
            # && / || 是短路运算，并返回操作数本身，不是强制返回 bool。
            a = self.expr(n["left"], env)
            return (
                self.expr(n["right"], env)
                if (truth(a) if n["operator"] == "&&" else not truth(a))
                else a
            )
        if t == "BinaryExpression":
            return self.binary(
                n["operator"], self.expr(n["left"], env), self.expr(n["right"], env)
            )
        if t == "AssignmentExpression":
            # 先计算左值位置，再计算右值；+= 等复合赋值通过相应二元运算完成。
            read, write = self.reference(n["left"], env)
            value = self.expr(n["right"], env)
            return write(
                value
                if n["operator"] == "="
                else self.binary(n["operator"][:-1], read(), value)
            )
        if t == "UpdateExpression":
            # 后缀 i++ 返回旧值，前缀 ++i 返回新值；栈指针正是依赖这一差别。
            read, write = self.reference(n["argument"], env)
            old = read()
            new = old + (1 if n["operator"] == "++" else -1)
            write(new)
            return new if n["prefix"] else old
        if t == "UnaryExpression":
            v = self.expr(n["argument"], env)
            op = n["operator"]
            if op == "!":
                return not truth(v)
            if op == "~":
                return i32(~i32(v))
            if op == "+":
                return number(v)
            if op == "-":
                return -number(v)
            if op == "void":
                return U
            if op == "typeof":
                return (
                    "undefined"
                    if v is U
                    else "boolean"
                    if isinstance(v, bool)
                    else "number"
                    if isinstance(v, (int, float))
                    else "string"
                    if isinstance(v, str)
                    else "function"
                    if callable(v)
                    else "object"
                )
        if t in ("CallExpression", "NewExpression"):
            # 配置任务的调用目标已绑定为 Python 函数/闭包；不使用 Python eval，
            # 也没有把源码字符串转交给 Node、ExecJS 或其他执行引擎。
            function = self.expr(n["callee"], env)
            args = [self.expr(x, env) for x in n["arguments"]]
            if not callable(function):
                raise TypeError(
                    f"Non-callable {type(function).__name__} via {n['callee']}"
                )
            return function(*args)
        if t == "FunctionExpression":
            return Function(n, env, self)
        raise TypeError("Unsupported expression " + t)

    def stmt(self, n, env):
        """执行语句；Return/Break/Continue 用专门异常传递到对应控制层。"""
        if n is None:
            return
        t = n["type"]
        if t == "BlockStatement":
            for child in n["body"]:
                self.stmt(child, env)
        elif t == "ExpressionStatement":
            self.expr(n["expression"], env)
        elif t == "VariableDeclaration":
            for dec in n["declarations"]:
                if dec.get("init") is not None:
                    env[dec["id"]["name"]] = self.expr(dec["init"], env)
        elif t == "IfStatement":
            self.stmt(
                n["consequent"]
                if truth(self.expr(n["test"], env))
                else n.get("alternate"),
                env,
            )
        elif t == "ForStatement":
            # 必须遵循 init -> test -> body -> update 的顺序。
            # continue 仍执行 update，break 则立即退出循环。
            if n["init"]["type"] == "VariableDeclaration":
                self.stmt(n["init"], env)
            else:
                self.expr(n["init"], env)
            while truth(self.expr(n["test"], env)):
                try:
                    self.stmt(n["body"], env)
                except Break:
                    break
                except Continue:
                    pass
                self.expr(n["update"], env)
        elif t == "ReturnStatement":
            raise Return(self.expr(n.get("argument"), env))
        elif t == "BreakStatement":
            raise Break()
        elif t == "ContinueStatement":
            raise Continue()
        elif t in ("DebuggerStatement", "EmptyStatement", "FunctionDeclaration"):
            pass
        else:
            raise TypeError("Unsupported statement " + t)
