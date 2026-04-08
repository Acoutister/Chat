from app import app, db, InvitationCode
import random
import string


def create_codes(num=5):
    """生成指定数量的随机8位大写字母+数字邀请码"""
    with app.app_context():
        new_codes = []
        for _ in range(num):
            # 生成 8 位随机字符串，如 "A8KF92XP"
            code = ''.join(random.choices(string.ascii_uppercase + string.digits, k=8))
            new_codes.append(code)
            db.session.add(InvitationCode(code=code))

        db.session.commit()

        print("\n🎉 成功生成了新的邀请码：")
        print("-" * 30)
        for c in new_codes:
            print(f"👉 {c}")
        print("-" * 30)
        print("把这些码发给你的朋友吧！每个码只能注册一次。\n")


if __name__ == '__main__':
    # 你想生成几个，就把括号里的数字改成几
    create_codes(5)