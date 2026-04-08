from app import app, db
from app import Message, Moment, Friendship, Comment, Like, Favorite


def reset_social_data():
    with app.app_context():
        print("⏳ 正在安全隔离用户数据，准备清理旧社交数据...")

        # 准备要重建的表单列表（不包含 User 和 InvitationCode）
        models_to_reset = [Message, Moment, Friendship, Comment, Like, Favorite]

        for model in models_to_reset:
            try:
                # 强行删除旧表
                model.__table__.drop(db.engine)
                print(f"[-] 成功摧毁旧表: {model.__tablename__}")
            except Exception as e:
                print(f"[!] 跳过表 {model.__tablename__} (可能本来就不存在)")

        print("\n✨ 正在以最新、最完美的结构重建社交数据表...")
        # create_all 只会创建当前数据库中缺失的表，所以它会把刚才删掉的表以最新结构建回来
        db.create_all()
        print("\n✅ 重建完成！你的用户数据（账号/密码/VIP）完好无损，聊天和好友引擎已焕然一新！")


if __name__ == '__main__':
    reset_social_data()