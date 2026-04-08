import sqlite3

# 连接到你的数据库
conn = sqlite3.connect('site.db')
cursor = conn.cursor()

# 删除版本记录表
cursor.execute("DROP TABLE IF EXISTS alembic_version")
conn.commit()
conn.close()

print("✅ 旧的迁移版本记录已清除！")