import sqlite3

def patch():
    conn = sqlite3.connect('site.db')
    cursor = conn.cursor()
    # 定义需要补齐的字段
    new_cols = [
        ('is_admin', 'BOOLEAN DEFAULT 0'),
        ('is_vip', 'BOOLEAN DEFAULT 0'),
        ('gender', 'VARCHAR(10)'),
        ('orientation', 'VARCHAR(20) DEFAULT "Normal"'),
        ('bio', 'VARCHAR(100) DEFAULT ""'),
        ('province', 'VARCHAR(20)'),
        ('is_diary_matching', 'BOOLEAN DEFAULT 0'),
        ('vip_expiration', 'DATETIME')
    ]
    for col, type_info in new_cols:
        try:
            cursor.execute(f"ALTER TABLE user ADD COLUMN {col} {type_info}")
            print(f"✅ 字段 {col} 补齐成功")
        except sqlite3.OperationalError:
            print(f"ℹ️ 字段 {col} 已存在，跳过")
    conn.commit()
    conn.close()
    print("数据库修复完成！")

if __name__ == "__main__":
    patch()