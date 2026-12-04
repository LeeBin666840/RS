"""纯 Python 企业查询：prepare 保存验证码会话，query 提交识别结果，probe 检查协议链路。"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from query_client import AccessRestrictedError, CustomsClient, result_stage

ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="command", required=True)
    for name in ("prepare", "query", "probe"):
        sub = subcommands.add_parser(name)
        sub.add_argument("--output", type=Path, default=ROOT / "output/query")
        sub.add_argument("--timeout", type=float, default=30)
        sub.add_argument("--state", type=Path, required=name == "query")
        if name != "prepare":
            sub.add_argument("--keyword", required=True)
        if name == "query":
            sub.add_argument("--captcha-code", required=True)
            sub.add_argument("--rx", help="仅转交调用方已有的 rx，不在此生成滑块结果")
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("--timeout 必须大于零")
    args.output.mkdir(parents=True, exist_ok=True)
    report = {
        "operation": args.command,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "success": False,
        "business_ok": False,
        "transport_success": False,
    }
    with CustomsClient(args.output, args.timeout) as client:
        try:
            state = args.state or args.output / "session.json"
            if args.command == "query":
                client.restore_state(state)
                result = client.query(args.keyword, args.captcha_code, rx=args.rx)
            else:
                captcha = client.prepare()
                report["captcha"] = captcha.metadata()
                print(f"验证码：{captcha.path.resolve()}（{captcha.media_type}）")
                if args.command == "prepare":
                    client.save_state(state)
                    report.update(
                        {
                            "stage": "captcha_ready",
                            "transport_success": True,
                            "state": str(state.resolve()),
                        }
                    )
                    print(f"对应会话：{state.resolve()}")
                    print(
                        "识别后使用 query 子命令提交；不要重新 prepare 或取另一张图片。"
                    )
                    return 0
                # 只做一次空码探测，验证 RS -> 业务层 -> 响应解密，不尝试识别或猜码。
                result = client.query(args.keyword, "")
            client.save_state(state)
            stage = result_stage(result)
            report.update(
                {
                    "stage": stage,
                    "transport_success": True,
                    "business_ok": result["ok"],
                    "success": result["ok"],
                    "response": result,
                }
            )
            print(json.dumps(result, ensure_ascii=False, indent=2))
            if not result["ok"]:
                print("已收到并解密业务响应；本次未取得企业查询成功结果。")
            return 0 if args.command == "probe" or result["ok"] else 2
        except Exception as exc:
            report.update(
                {
                    "stage": "access_restricted"
                    if isinstance(exc, AccessRestrictedError)
                    else "failed",
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )
            print(f"查询流程失败：{exc}", file=sys.stderr)
            return 1
        finally:
            report["trace"] = client.trace
            (args.output / "run.json").write_text(
                json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
            )


if __name__ == "__main__":
    raise SystemExit(main())
