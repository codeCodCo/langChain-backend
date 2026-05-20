"""
用户创建 CLI 工具

用法: python -m src.api.cli.create_user --code admin --name 管理员 --password xxx
"""

import argparse
import asyncio
import sys

from sqlmodel import select

from src.core.db.database import get_background_session
from src.api.models.db.user import User


async def create_user(code: str, name: str, password: str) -> None:
    """创建用户"""
    async with get_background_session() as session:
        # 检查用户是否已存在
        result = await session.execute(select(User).where(User.code == code))
        if result.scalar_one_or_none():
            print(f"错误: 用户编码 '{code}' 已存在")
            sys.exit(1)

        # 创建用户
        hashed_password = User.hash_password(password)
        user = User(
            name=name,
            code=code,
            email=f"{code}@example.com",  # 默认邮箱
            hashed_password=hashed_password,
        )
        session.add(user)
        await session.commit()
        await session.refresh(user)

        print(f"用户创建成功:")
        print(f"  ID: {user.id}")
        print(f"  用户名: {user.name}")
        print(f"  用户编码: {user.code}")


def main() -> None:
    parser = argparse.ArgumentParser(description="创建系统用户")
    parser.add_argument("--code", required=True, help="用户编码（用于登录）")
    parser.add_argument("--name", required=True, help="用户名")
    parser.add_argument("--password", required=True, help="密码")

    args = parser.parse_args()

    asyncio.run(create_user(args.code, args.name, args.password))


if __name__ == "__main__":
    main()
