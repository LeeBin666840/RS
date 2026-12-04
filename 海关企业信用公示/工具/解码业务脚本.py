"""静态还原业务脚本的字符串表，便于分析接口；不执行 JavaScript。

只处理当前业务脚本的字符串数组、数组轮转校验和与常量下标读取。
不会运行 DOM、反调试、自修改代码或脚本的任何网络请求。
"""

import argparse
import json
import math
import operator
import re
from pathlib import Path

import esprima


def walk(node):
    if isinstance(node, dict):
        yield node
        for key, value in node.items():
            if key != "range":
                yield from walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from walk(value)


def decode(source):
    ast = esprima.parseScript(source, {"range": True}).toDict()
    nodes = list(walk(ast))
    table = next(
        [item["value"] for item in node["elements"]]
        for node in nodes
        if node.get("type") == "ArrayExpression"
        and len(node["elements"]) > 30
        and all(
            item
            and item.get("type") == "Literal"
            and isinstance(item.get("value"), str)
            for item in node["elements"]
        )
    )
    decoder = None
    for node in ast["body"]:
        if node["type"] != "FunctionDeclaration":
            continue
        raw = source[slice(*node["range"])]
        match = re.search(r"([\w$]+)\s*=\s*\1\s*-\s*(0x[0-9a-fA-F]+|\d+)", raw)
        if match and len(raw) < 15000:
            decoder, offset = node["id"]["name"], int(match[2], 0)
            break
    if decoder is None:
        raise ValueError("未找到当前形式的下标解码器")
    aliases = {decoder}
    for _ in range(15):
        before = len(aliases)
        for node in nodes:
            if (
                node.get("type") == "VariableDeclarator"
                and node.get("init", {}).get("type") == "Identifier"
                and node["init"]["name"] in aliases
            ):
                aliases.add(node["id"]["name"])
        if len(aliases) == before:
            break

    def value(node):
        kind = node["type"]
        if kind == "Literal":
            return node["value"]
        if kind == "UnaryExpression":
            return (
                -value(node["argument"])
                if node["operator"] == "-"
                else +value(node["argument"])
            )
        if kind == "BinaryExpression":
            operations = {
                "+": operator.add,
                "-": operator.sub,
                "*": operator.mul,
                "/": operator.truediv,
                "%": operator.mod,
            }
            return operations[node["operator"]](
                value(node["left"]), value(node["right"])
            )
        if kind == "CallExpression":
            name = node["callee"].get("name")
            if name in aliases:
                return table[int(value(node["arguments"][0])) - offset]
            if name == "parseInt":
                text = str(value(node["arguments"][0]))
                match = re.match(r"\s*([+-]?\d+)", text)
                return int(match[1]) if match else float("nan")
        raise ValueError(f"不支持的静态校验表达式：{kind}")

    rotation = next(
        node
        for node in nodes
        if node.get("type") == "CallExpression"
        and node.get("callee", {}).get("type") == "FunctionExpression"
        and len(node["arguments"]) == 2
        and node["arguments"][1].get("type") == "Literal"
        and isinstance(node["arguments"][1].get("value"), int)
        and any(n.get("type") == "WhileStatement" for n in walk(node["callee"]["body"]))
    )
    checksum = next(
        n["block"]["body"][0]["declarations"][0]["init"]
        for n in walk(rotation["callee"]["body"])
        if n.get("type") == "TryStatement"
    )
    target = rotation["arguments"][1]["value"]
    for shifts in range(len(table)):
        try:
            result = value(checksum)
        except (ValueError, IndexError, ZeroDivisionError):
            result = float("nan")
        if not math.isnan(result) and result == target:
            break
        table.append(table.pop(0))
    else:
        raise ValueError("字符串数组轮转校验未匹配")

    edits = []
    for node in nodes:
        if (
            node.get("type") == "CallExpression"
            and node["callee"].get("name") in aliases
            and len(node["arguments"]) == 1
        ):
            argument = node["arguments"][0]
            if argument["type"] == "Literal" and isinstance(argument["value"], int):
                edits.append(
                    (
                        *node["range"],
                        json.dumps(
                            table[argument["value"] - offset], ensure_ascii=False
                        ),
                    )
                )
    for start, end, text in sorted(edits, reverse=True):
        source = source[:start] + text + source[end:]
    return source, {
        "decoder": decoder,
        "offset": offset,
        "rotation": shifts,
        "replacements": len(edits),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+", type=Path)
    args = parser.parse_args()
    for path in args.files:
        result, metadata = decode(path.read_text(encoding="utf-8"))
        output = path.with_suffix(".decoded.js")
        output.write_text(result, encoding="utf-8")
        print(output, metadata)


if __name__ == "__main__":
    main()
