"""首次初始化与本机账号创建。不接受命令行明文密码。"""

import argparse
import re
from getpass import getpass

from .policy import PERMISSIONS
from .store import AuthStore, Conflict, USERNAME, auth_directory, initialize


def main():
    parser = argparse.ArgumentParser(description="风控工作台账号管理")
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init", help="生成签名密钥并创建首个管理员")
    init.add_argument("username")
    add = sub.add_parser("add", help="创建其他用户")
    add.add_argument("username")
    add.add_argument("--role", choices=PERMISSIONS, default="applicant")
    sub.add_parser("rotate-key", help="停服后更换签名密钥，并注销全部用户")
    args = parser.parse_args()
    directory = auth_directory()
    if args.command == "rotate-key":
        try:
            AuthStore(directory).rotate_key_offline()
        except (RuntimeError, OSError) as exc:
            parser.error(str(exc))
        print("已更换签名密钥并撤销所有会话，请重新启动服务")
        return
    if not re.fullmatch(USERNAME, args.username):
        parser.error("用户名需为 3～64 位字母、数字、下划线、点或短横线，不能以点或短横线开头")
    if args.command == "init" and (directory / "signing.key").exists():
        parser.error("密钥已存在，使用 add 创建账号")
    password = getpass("密码（12～128 位）: ")
    if (
        not password.strip()
        or not 12 <= len(password) <= 128
        or password != getpass("再次输入密码: ")
    ):
        parser.error("密码不符合要求或两次输入不一致")
    if args.command == "init":
        try:
            initialize(directory)
        except FileExistsError as exc:
            parser.error(str(exc))
    role = getattr(args, "role", "admin")
    try:
        AuthStore(directory).create_user(args.username, password, role)
    except (Conflict, ValueError, RuntimeError) as exc:
        parser.error(str(exc))
    print(f"已创建 {args.username.lower()}（{role}）")


if __name__ == "__main__":
    main()
