from flask import Flask, render_template, request, redirect, url_for, jsonify, session
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, timedelta, timezone
from functools import wraps
import os
from werkzeug.utils import secure_filename
from flask_socketio import SocketIO, emit, join_room, leave_room
from PIL import Image
from sqlalchemy import or_, and_

app = Flask(__name__)
app.config['SECRET_KEY'] = 'feibo_yuqing_123'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///site.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

app.config['UPLOAD_FOLDER'] = os.path.join(app.root_path, 'static', 'uploads')
app.config['ALLOWED_EXTENSIONS'] = {'png', 'jpg', 'jpeg', 'gif', 'mp3', 'wav', 'ogg', 'webm', 'pdf', 'doc', 'docx',
                                    'txt', 'zip'}
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024

db = SQLAlchemy(app)
migrate = Migrate(app, db, render_as_batch=True)
socketio = SocketIO(app, cors_allowed_origins="*")


# ==========================================
# 工具函数与权限拦截器
# ==========================================
def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login'))
        user = db.session.get(User, session['user_id'])
        if not user:
            session.clear()
            return redirect(url_for('login'))

        if user.is_vip and user.vip_expiration:
            exp_time = user.vip_expiration.replace(tzinfo=timezone.utc).timestamp()
            now_time = datetime.now(timezone.utc).timestamp()
            if now_time > exp_time:
                user.is_vip = False
                user.vip_expiration = None
                db.session.commit()
        return f(*args, **kwargs)

    return decorated_function


def local_only(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if request.remote_addr not in ['127.0.0.1', '::1']:
            return "Access Denied: Only localhost can access this page.", 403
        return f(*args, **kwargs)

    return decorated_function


def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in app.config['ALLOWED_EXTENSIONS']


def get_file_type(filename):
    ext = filename.rsplit('.', 1)[1].lower()
    if ext in {'png', 'jpg', 'jpeg', 'gif'}:
        return 'image'
    elif ext in {'mp3', 'wav', 'ogg', 'webm'}:
        return 'audio'
    else:
        return 'file'


def now_utc():
    return datetime.now(timezone.utc)


def compress_and_save_image(file_obj, save_path, max_width=800, quality=80):
    try:
        img = Image.open(file_obj)
        if img.mode in ("RGBA", "P"): img = img.convert("RGB")
        if img.width > max_width:
            ratio = max_width / img.width
            new_height = int(img.height * ratio)
            img = img.resize((max_width, new_height), Image.Resampling.LANCZOS)
        img.save(save_path, optimize=True, quality=quality)
        return True
    except Exception as e:
        print(f"压缩图片失败: {e}")
        file_obj.seek(0)
        file_obj.save(save_path)
        return False


def format_message(m, u=None):
    if not u: u = db.session.get(User, m.user_id)
    try:
        local_time = m.date_posted.replace(tzinfo=timezone.utc).astimezone(tz=None).strftime('%H:%M')
    except:
        local_time = "未知"

    # ✨ 开发者/管理员身份鉴定
    user_label = "普通用户"
    if u:
        if u.id == 1:
            user_label = "开发者"
        elif u.is_admin:
            user_label = "管理员"
        elif u.is_vip:
            user_label = "VIP会员"

    return {
        "id": m.id, "sender_id": m.user_id, "receiver_id": m.receiver_id,
        "user": u.nickname if u and u.nickname else (u.username if u else "?"),
        "avatar": u.avatar if u else None, "is_admin": u.is_admin if u else False, "is_vip": u.is_vip if u else False,
        "user_label": user_label, "gender": u.gender if u else None,
        "self_attribute": u.self_attribute if u else None, "orientation": u.orientation if u else None,
        "content": m.content if m.content else "", "reply_text": getattr(m, 'reply_text', None), "time": local_time,
        "file_type": m.file_type, "file_path": m.file_path, "file_name": m.file_name, "is_deleted": m.is_deleted
    }


# ==========================================
# 数据库模型
# ==========================================
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(20), unique=True, nullable=False)
    password = db.Column(db.String(60), nullable=False)
    nickname = db.Column(db.String(50), nullable=True)
    is_online = db.Column(db.Boolean, default=False)
    last_active = db.Column(db.DateTime, default=now_utc)
    avatar = db.Column(db.String(200), nullable=True)
    bg_image = db.Column(db.String(200), nullable=True)
    gender = db.Column(db.String(10), nullable=True)
    self_attribute = db.Column(db.String(20), nullable=True)
    orientation = db.Column(db.String(20), nullable=True)
    bio = db.Column(db.String(50), nullable=True)
    province = db.Column(db.String(20), nullable=True)
    is_matching = db.Column(db.Boolean, default=False)
    matched_with_id = db.Column(db.Integer, nullable=True)
    is_diary_matching = db.Column(db.Boolean, default=False)
    is_admin = db.Column(db.Boolean, default=False)
    is_vip = db.Column(db.Boolean, default=False)
    vip_expiration = db.Column(db.DateTime, nullable=True)


class Message(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    content = db.Column(db.String(500), nullable=True)
    reply_text = db.Column(db.String(500), nullable=True)
    date_posted = db.Column(db.DateTime, default=now_utc, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    receiver_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True, index=True)
    file_type = db.Column(db.String(20), nullable=True)
    file_path = db.Column(db.String(200), nullable=True)
    file_name = db.Column(db.String(200), nullable=True)
    is_read = db.Column(db.Boolean, default=False)
    is_deleted = db.Column(db.Boolean, default=False)


class Moment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    content = db.Column(db.Text, nullable=True)
    image_path = db.Column(db.String(200), nullable=True)
    date_posted = db.Column(db.DateTime, default=now_utc, index=True)
    likes = db.Column(db.Integer, default=0)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    is_pinned = db.Column(db.Boolean, default=False)  # ✨ 新增置顶字段


class Like(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    moment_id = db.Column(db.Integer, db.ForeignKey('moment.id'), nullable=False)


class Comment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    content = db.Column(db.String(300), nullable=False)
    date_posted = db.Column(db.DateTime, default=now_utc)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    moment_id = db.Column(db.Integer, db.ForeignKey('moment.id'), nullable=False)


class Favorite(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    moment_id = db.Column(db.Integer, db.ForeignKey('moment.id'), nullable=False)
    date_favorited = db.Column(db.DateTime, default=now_utc)


class Friendship(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    friend_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    status = db.Column(db.String(20), default='pending', index=True)
    created_at = db.Column(db.DateTime, default=now_utc)


class InvitationCode(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(20), unique=True, nullable=False)
    is_used = db.Column(db.Boolean, default=False)
    used_by_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    created_at = db.Column(db.DateTime, default=now_utc)


class Diary(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    content = db.Column(db.Text, nullable=False)
    image_path = db.Column(db.String(200), nullable=True)
    date_posted = db.Column(db.DateTime, default=now_utc, index=True)


class DiaryExchange(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user1_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    user2_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    status = db.Column(db.String(20), default='pending')
    exchange_type = db.Column(db.String(20), default='random')
    start_date = db.Column(db.DateTime, default=now_utc)


# ==========================================
# WebSocket 实时通信处理
# ==========================================
@socketio.on('connect')
def handle_connect():
    if 'user_id' in session:
        user = db.session.get(User, session['user_id'])
        if user:
            user.is_online = True
            user.last_active = now_utc()
            db.session.commit()
            join_room(f"user_{user.id}")
            join_room("public_room")


@socketio.on('disconnect')
def handle_disconnect():
    if 'user_id' in session:
        user = db.session.get(User, session['user_id'])
        if user:
            user.is_online = False
            user.last_active = now_utc()
            db.session.commit()


# ==========================================
# 基础页面与路由
# ==========================================
@app.route('/admin')
@local_only
def admin_panel(): return render_template('admin.html')


@app.route('/api/admin/stats')
@local_only
def admin_stats(): return jsonify(
    {"online_count": User.query.filter_by(is_online=True).count(), "total_users": User.query.count(),
     "total_moments": Moment.query.count()})


@app.route('/api/admin/users')
@local_only
def admin_users(): return jsonify([{"id": u.id, "username": u.username, "nickname": u.nickname, "is_admin": u.is_admin,
                                    "is_vip": u.is_vip, "is_online": u.is_online} for u in User.query.all()])


@app.route('/api/admin/batch_update_roles', methods=['POST'])
@local_only
def batch_update_roles():
    data, user_ids, action = request.json, request.json.get('user_ids', []), request.json.get('action')
    if not user_ids or not action: return jsonify({"ok": 0, "error": "无效的参数"}), 400
    for u in User.query.filter(User.id.in_(user_ids)).all():
        if action == 'set_vip':
            u.is_vip, u.vip_expiration = True, now_utc() + timedelta(days=3650)
        elif action == 'cancel_vip':
            u.is_vip, u.vip_expiration = False, None
        elif action == 'set_admin':
            u.is_admin = True
        elif action == 'cancel_admin':
            u.is_admin = False
    db.session.commit()
    return jsonify({"ok": 1})


@app.route('/')
def home(): return redirect(url_for('login'))


@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username, password, gender, self_attribute, orientation, bio = request.form.get('username'), request.form.get(
            'password'), request.form.get('gender'), request.form.get('self_attribute'), request.form.get(
            'orientation'), request.form.get('bio', '')[:50]
        if User.query.filter_by(username=username).first(): return render_template('register.html',
                                                                                   error="该账号已被注册")
        new_user = User(username=username, password=generate_password_hash(password), nickname=username, gender=gender,
                        self_attribute=self_attribute, orientation=orientation, bio=bio)
        if User.query.count() == 0: new_user.is_admin = True
        db.session.add(new_user)
        db.session.commit()
        return redirect(url_for('login'))
    return render_template('register.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        user = User.query.filter_by(username=request.form['username']).first()
        if user and check_password_hash(user.password, request.form['password']):
            session['user_id'], session[
                'username'], user.is_online, user.last_active = user.id, user.username, True, now_utc()
            b_msg = Message(user_id=user.id, receiver_id=None,
                            content=f"{user.nickname or user.username} 进入了淤青大厅", file_type='system')
            db.session.add(b_msg)
            db.session.commit()
            socketio.emit('new_message', format_message(b_msg, user), room="public_room")
            return redirect(url_for('chat'))
        return render_template('login.html', error="用户名或密码错误")
    return render_template('login.html')


@app.route('/logout')
def logout():
    if 'user_id' in session:
        user = db.session.get(User, session['user_id'])
        if user: user.is_online = False; user.is_matching = False; user.is_diary_matching = False; db.session.commit()
    session.clear()
    return redirect(url_for('login'))


@app.route('/chat')
@login_required
def chat():
    user = db.session.get(User, session['user_id'])
    return render_template('chat.html',
                           user_id=user.id, username=user.username, nickname=user.nickname or user.username,
                           avatar=user.avatar or "", gender=user.gender or "", self_attribute=user.self_attribute or "",
                           orientation=user.orientation or "",
                           bio=user.bio or "", bg_image=user.bg_image or "", is_admin=bool(user.is_admin),
                           is_vip=bool(user.is_vip))


# ==========================================
# 个人中心与联系人 API
# ==========================================
@app.route('/api/redeem', methods=['POST'])
@login_required
def redeem():
    code = request.json.get('code')
    if not code: return jsonify({"ok": 0, "error": "兑换码不能为空"})
    inv_record = InvitationCode.query.filter_by(code=code, is_used=False).first()
    if not inv_record: return jsonify({"ok": 0, "error": "兑换码无效或已被使用"})
    inv_record.is_used, inv_record.used_by_id = True, session['user_id']
    user = db.session.get(User, session['user_id'])
    user.is_vip, user.vip_expiration = True, now_utc() + timedelta(days=30)
    db.session.commit()
    return jsonify({"ok": 1})


@app.route('/api/upload_avatar', methods=['POST'])
@login_required
def upload_avatar():
    user = db.session.get(User, session['user_id'])
    if not user.is_vip and not user.is_admin: return jsonify({"ok": 0, "error": "非VIP会员无法修改头像"})
    file = request.files.get('avatar')
    if file and allowed_file(file.filename) and get_file_type(file.filename) == 'image':
        save_name = f"avatar_{session['user_id']}_{datetime.now().strftime('%Y%m%d%H%M%S')}_{secure_filename(file.filename)}"
        compress_and_save_image(file, os.path.join(app.config['UPLOAD_FOLDER'], save_name), max_width=400, quality=85)
        user.avatar = save_name
        db.session.commit()
        return jsonify({"ok": 1, "avatar": save_name})
    return jsonify({"ok": 0, "error": "无效的图片格式"})


@app.route('/api/upload_bg', methods=['POST'])
@login_required
def upload_bg():
    file = request.files.get('bg_image')
    if file and allowed_file(file.filename) and get_file_type(file.filename) == 'image':
        save_name = f"bg_{session['user_id']}_{datetime.now().strftime('%Y%m%d%H%M%S')}_{secure_filename(file.filename)}"
        compress_and_save_image(file, os.path.join(app.config['UPLOAD_FOLDER'], save_name), max_width=1080, quality=75)
        user = db.session.get(User, session['user_id'])
        user.bg_image = save_name
        db.session.commit()
        return jsonify({"ok": 1, "bg_image": save_name})
    return jsonify({"ok": 0, "error": "无效的图片格式"})


@app.route('/api/update_profile', methods=['POST'])
@login_required
def update_profile():
    user, data = db.session.get(User, session['user_id']), request.get_json(silent=True) or {}
    if 'nickname' in data and data['nickname'].strip(): user.nickname = data['nickname'].strip()
    if 'gender' in data: user.gender = data['gender']
    if 'self_attribute' in data: user.self_attribute = data['self_attribute']
    if 'orientation' in data: user.orientation = data['orientation']
    if 'bio' in data: user.bio = data['bio'][:50]
    db.session.commit()
    return jsonify({"ok": 1})


@app.route('/api/user/<int:uid>')
@login_required
def get_user_profile(uid):
    u = db.session.get(User, uid)
    if not u: return jsonify({"error": "not found"}), 404
    my_id = session['user_id']
    is_friend = Friendship.query.filter(((Friendship.user_id == my_id) & (Friendship.friend_id == uid)) | (
                (Friendship.user_id == uid) & (Friendship.friend_id == my_id)),
                                        Friendship.status == 'accepted').first() is not None
    moments_data = [{"id": m.id, "content": m.content, "image": m.image_path,
                     "time": m.date_posted.replace(tzinfo=timezone.utc).astimezone(tz=None).strftime('%m-%d %H:%M'),
                     "likes": m.likes, "is_pinned": m.is_pinned} for m in
                    Moment.query.filter_by(user_id=uid).order_by(Moment.is_pinned.desc(),
                                                                 Moment.date_posted.desc()).all()]

    user_label = "普通用户"
    if u.id == 1:
        user_label = "开发者"
    elif u.is_admin:
        user_label = "管理员"
    elif u.is_vip:
        user_label = "VIP会员"

    return jsonify({"id": u.id, "nickname": u.nickname or u.username, "username": u.username, "avatar": u.avatar,
                    "gender": u.gender or "未知", "self_attribute": u.self_attribute or "未设置",
                    "orientation": u.orientation or "未设置", "bio": u.bio or "这个人很懒，什么都没写",
                    "user_label": user_label, "is_admin": u.is_admin, "is_friend": is_friend, "is_me": u.id == my_id,
                    "moments": moments_data})


@app.route('/api/contacts')
@login_required
def contacts():
    uid = session['user_id']
    friends_data = []
    for f in Friendship.query.filter(
            ((Friendship.user_id == uid) | (Friendship.friend_id == uid)) & (Friendship.status == 'accepted')).all():
        fid = f.friend_id if f.user_id == uid else f.user_id
        u = db.session.get(User, fid)
        if u: friends_data.append({"id": u.id, "username": u.nickname, "avatar": u.avatar, "is_online": u.is_online,
                                   "unread": Message.query.filter_by(user_id=fid, receiver_id=uid, is_read=False,
                                                                     is_deleted=False).count()})
    return jsonify(friends_data)


@app.route('/api/friend_requests', methods=['GET'])
@login_required
def friend_requests():
    return jsonify([{"id": r.id, "requester_id": db.session.get(User, r.user_id).id,
                     "username": db.session.get(User, r.user_id).nickname,
                     "avatar": db.session.get(User, r.user_id).avatar} for r in
                    Friendship.query.filter_by(friend_id=session['user_id'], status='pending').all() if
                    db.session.get(User, r.user_id)])


@app.route('/api/add_friend/<int:target_id>', methods=['POST'])
@login_required
def add_friend(target_id):
    uid, user = session['user_id'], db.session.get(User, session['user_id'])
    if not user.is_vip and not user.is_admin and Friendship.query.filter(
        ((Friendship.user_id == uid) | (Friendship.friend_id == uid)),
        Friendship.status == 'accepted').count() >= 3: return jsonify(
        {"ok": 0, "error": "非会员好友上限为3人，请升级VIP解锁无限好友！"})
    if not Friendship.query.filter(((Friendship.user_id == uid) & (Friendship.friend_id == target_id)) | (
            (Friendship.user_id == target_id) & (Friendship.friend_id == uid))).first():
        db.session.add(Friendship(user_id=uid, friend_id=target_id))
        db.session.commit()
    return jsonify({"ok": 1})


@app.route('/api/accept_friend/<int:req_id>', methods=['POST'])
@login_required
def accept_friend(req_id):
    uid, user = session['user_id'], db.session.get(User, session['user_id'])
    req = db.session.get(Friendship, req_id)
    if req and req.friend_id == uid:
        if not user.is_vip and not user.is_admin and Friendship.query.filter(
            ((Friendship.user_id == uid) | (Friendship.friend_id == uid)),
            Friendship.status == 'accepted').count() >= 3: return jsonify(
            {"ok": 0, "error": "您的好友数量已达非会员上限(3人)，请升级VIP！"})
        req.status = 'accepted'
        msg = Message(user_id=uid, receiver_id=req.user_id, content="我们已经是好友啦，开始聊天吧！")
        db.session.add(msg);
        db.session.commit()
        socketio.emit('new_message', format_message(msg, user), room=f"user_{req.user_id}");
        socketio.emit('new_message', format_message(msg, user), room=f"user_{uid}")
        return jsonify({"ok": 1})
    return jsonify({"ok": 0})


# ==========================================
# 聊天与动态 API
# ==========================================
@app.route('/api/send', methods=['POST'])
@login_required
def send():
    user = db.session.get(User, session['user_id'])
    file = request.files.get('file')
    file_type = get_file_type(file.filename) if file and allowed_file(file.filename) else None
    if file_type == 'image' and not user.is_vip and not user.is_admin: return jsonify(
        {"ok": 0, "error": "非VIP会员无法发送图片"}), 403
    msg = Message(user_id=user.id, receiver_id=request.form.get('receiver_id', type=int),
                  content=request.form.get('content', ''), reply_text=request.form.get('reply_text', None))
    if file and file_type:
        fname = secure_filename(file.filename)
        save_name, save_path = f"{datetime.now().strftime('%Y%m%d%H%M%S')}_{fname}", os.path.join(
            app.config['UPLOAD_FOLDER'], f"{datetime.now().strftime('%Y%m%d%H%M%S')}_{fname}")
        if file_type == 'image':
            compress_and_save_image(file, save_path, max_width=800, quality=80)
        else:
            file.save(save_path)
        msg.file_type, msg.file_path, msg.file_name = file_type, save_name, fname
    db.session.add(msg);
    db.session.commit()
    msg_dict = format_message(msg, user)
    if msg.receiver_id:
        socketio.emit('new_message', msg_dict, room=f"user_{msg.receiver_id}");
        socketio.emit('new_message', msg_dict, room=f"user_{msg.user_id}")
    else:
        socketio.emit('new_message', msg_dict, room="public_room")
    return jsonify({"ok": 1})


@app.route('/api/public-messages')
@login_required
def public_messages():
    last_id, before_id, query = request.args.get('last_id', 0, type=int), request.args.get('before_id', 0,
                                                                                           type=int), Message.query.filter(
        Message.receiver_id == None)
    if before_id > 0:
        msgs = query.filter(Message.id < before_id).order_by(Message.date_posted.desc()).limit(30).all()[::-1]
    elif last_id > 0:
        msgs = query.filter(Message.id > last_id).order_by(Message.date_posted.asc()).all()
    else:
        msgs = query.order_by(Message.date_posted.desc()).limit(30).all()[::-1]
    user_dict = {u.id: u for u in
                 User.query.filter(User.id.in_(list(set([m.user_id for m in msgs])))).all()} if msgs else {}
    return jsonify([format_message(m, user_dict.get(m.user_id)) for m in msgs])


@app.route('/api/private-messages')
@login_required
def private_messages():
    uid, last_id, before_id, with_uid = session['user_id'], request.args.get('last_id', 0, type=int), request.args.get(
        'before_id', 0, type=int), request.args.get('with', type=int)
    query = Message.query.filter((((Message.user_id == uid) & (Message.receiver_id == with_uid)) | (
                (Message.user_id == with_uid) & (Message.receiver_id == uid))))
    if before_id > 0:
        msgs = query.filter(Message.id < before_id).order_by(Message.date_posted.desc()).limit(30).all()[::-1]
    elif last_id > 0:
        msgs = query.filter(Message.id > last_id).order_by(Message.date_posted.asc()).all()
    else:
        msgs = query.order_by(Message.date_posted.desc()).limit(30).all()[::-1]
    unread_msgs = [m for m in msgs if m.receiver_id == uid and not m.is_read and not m.is_deleted]
    if unread_msgs:
        for m in unread_msgs: m.is_read = True
        db.session.commit()
    user_dict = {u.id: u for u in
                 User.query.filter(User.id.in_(list(set([m.user_id for m in msgs])))).all()} if msgs else {}
    return jsonify([format_message(m, user_dict.get(m.user_id)) for m in msgs])


@app.route('/api/messages/<int:msg_id>', methods=['DELETE'])
@login_required
def delete_message(msg_id):
    user, m = db.session.get(User, session['user_id']), db.session.get(Message, msg_id)
    if m and (m.user_id == user.id or user.is_admin):
        m.is_deleted = True;
        db.session.commit();
        return jsonify({"ok": 1})
    return jsonify({"ok": 0, "error": "无权限或消息不存在"}), 403


@app.route('/api/deleted_messages')
@login_required
def get_deleted_messages(): return jsonify([m.id for m in Message.query.filter_by(is_deleted=True).all()])


@app.route('/api/conversations')
@login_required
def get_conversations():
    uid = session['user_id']
    friendships = Friendship.query.filter(
        ((Friendship.user_id == uid) | (Friendship.friend_id == uid)) & (Friendship.status == 'accepted')).all()
    friend_ids = [f.friend_id if f.user_id == uid else f.user_id for f in friendships]
    chatted_ids = set(
        [m.receiver_id for m in Message.query.filter_by(user_id=uid).filter(Message.receiver_id != None).all()] + [
            m.user_id for m in Message.query.filter_by(receiver_id=uid).all()])
    friends_conv, temp_conv = [], []
    for target_id in set(friend_ids).union(chatted_ids):
        target_user = db.session.get(User, target_id)
        if not target_user: continue
        last_msg = Message.query.filter(((Message.user_id == uid) & (Message.receiver_id == target_id)) | (
                    (Message.user_id == target_id) & (Message.receiver_id == uid))).order_by(
            Message.date_posted.desc()).first()
        unread_count = Message.query.filter_by(user_id=target_id, receiver_id=uid, is_read=False,
                                               is_deleted=False).count()
        local_time, content_preview, raw_time = "", "开始聊天吧~", 0
        if last_msg:
            try:
                local_time, raw_time = last_msg.date_posted.replace(tzinfo=timezone.utc).astimezone(tz=None).strftime(
                    '%m-%d %H:%M'), last_msg.date_posted.timestamp()
            except:
                pass
            content_preview = "[该消息已被删除]" if last_msg.is_deleted else (
                last_msg.content if last_msg.content else f"[{'图片' if last_msg.file_type == 'image' else '多媒体'}]")
        msg_data = {"id": target_user.id, "username": target_user.nickname or target_user.username,
                    "avatar": target_user.avatar, "last_msg_text": content_preview, "last_msg_time": local_time,
                    "raw_time": raw_time, "unread": unread_count, "is_online": target_user.is_online}
        if target_id in friend_ids:
            friends_conv.append(msg_data)
        elif last_msg:
            temp_conv.append(msg_data)
    friends_conv.sort(key=lambda x: x['raw_time'], reverse=True);
    temp_conv.sort(key=lambda x: x['raw_time'], reverse=True)
    public_msg = Message.query.filter_by(receiver_id=None).order_by(Message.date_posted.desc()).first()
    pub_preview, pub_time = "点击进入淤青大厅，发现有趣的灵魂", ""
    if public_msg:
        try:
            pub_time = public_msg.date_posted.replace(tzinfo=timezone.utc).astimezone(tz=None).strftime('%m-%d %H:%M')
        except:
            pass
        sender = db.session.get(User, public_msg.user_id)
        pub_preview = public_msg.content if public_msg.file_type == 'system' else f"{sender.nickname if sender else '某人'}: {public_msg.content or '[多媒体]'}"
    return jsonify({"friends": friends_conv, "temp": temp_conv, "public_preview": pub_preview, "public_time": pub_time})


@app.route('/api/moments', methods=['GET', 'POST'])
@login_required
def handle_moments():
    uid, user = session['user_id'], db.session.get(User, session['user_id'])
    if request.method == 'POST':
        moment = Moment(user_id=uid, content=request.form.get('content', ''))
        file = request.files.get('image')
        if file and allowed_file(file.filename):
            if not user.is_vip and not user.is_admin: return jsonify(
                {"ok": 0, "error": "非VIP会员无法发布带图动态"}), 403
            save_name = f"moment_{datetime.now().strftime('%Y%m%d%H%M%S')}_{secure_filename(file.filename)}"
            compress_and_save_image(file, os.path.join(app.config['UPLOAD_FOLDER'], save_name), max_width=1080,
                                    quality=80)
            moment.image_path = save_name
        db.session.add(moment);
        db.session.commit()
        return jsonify({"ok": 1})
    else:
        # ✨ 按置顶降序，再按时间降序
        moments = Moment.query.order_by(Moment.is_pinned.desc(), Moment.date_posted.desc()).all()
        user_dict = {u.id: u for u in User.query.filter(User.id.in_(list(set([m.user_id for m in moments])))).all()}
        res = []
        for m in moments:
            u = user_dict.get(m.user_id)

            u_label = "普通用户"
            if u:
                if u.id == 1:
                    u_label = "开发者"
                elif u.is_admin:
                    u_label = "管理员"
                elif u.is_vip:
                    u_label = "VIP会员"

            comments_data = [{"user": db.session.get(User, c.user_id).nickname, "content": c.content} for c in
                             Comment.query.filter_by(moment_id=m.id).order_by(Comment.date_posted.asc()).all() if
                             db.session.get(User, c.user_id)]
            res.append({
                "id": m.id, "sender_id": m.user_id, "user": u.nickname if u else "?",
                "avatar": u.avatar if u else None, "is_admin": u.is_admin if u else False,
                "is_vip": u.is_vip if u else False,
                "user_label": u_label,
                "time": m.date_posted.replace(tzinfo=timezone.utc).astimezone(tz=None).strftime('%m-%d %H:%M'),
                "content": m.content, "image": m.image_path, "likes": m.likes,
                "is_pinned": m.is_pinned,  # ✨ 新增置顶状态返回
                "is_liked": Like.query.filter_by(user_id=uid, moment_id=m.id).first() is not None,
                "is_favorited": Favorite.query.filter_by(user_id=uid, moment_id=m.id).first() is not None,
                "is_owner": m.user_id == uid, "comments": comments_data
            })
        return jsonify(res)


@app.route('/api/moments/<int:moment_id>', methods=['DELETE'])
@login_required
def delete_moment(moment_id):
    uid, user, m = session['user_id'], db.session.get(User, session['user_id']), db.session.get(Moment, moment_id)
    if m and (m.user_id == uid or user.is_admin):
        Like.query.filter_by(moment_id=m.id).delete();
        Comment.query.filter_by(moment_id=m.id).delete();
        Favorite.query.filter_by(moment_id=m.id).delete();
        db.session.delete(m);
        db.session.commit()
        return jsonify({"ok": 1})
    return jsonify({"ok": 0, "error": "无权限或动态不存在"}), 403


# ✨ 新增：管理员置顶动态 API
@app.route('/api/moments/<int:moment_id>/pin', methods=['POST'])
@login_required
def pin_moment(moment_id):
    user = db.session.get(User, session['user_id'])
    if not user.is_admin: return jsonify({"ok": 0, "error": "无权限"}), 403
    m = db.session.get(Moment, moment_id)
    if m:
        m.is_pinned = not m.is_pinned
        db.session.commit()
        return jsonify({"ok": 1, "is_pinned": m.is_pinned})
    return jsonify({"ok": 0})


@app.route('/api/moments/<int:moment_id>/like', methods=['POST'])
@login_required
def toggle_like(moment_id):
    uid, m = session['user_id'], db.session.get(Moment, moment_id)
    if not m: return jsonify({"error": "not found"}), 404
    existing_like = Like.query.filter_by(user_id=uid, moment_id=m.id).first()
    if existing_like:
        db.session.delete(existing_like); m.likes = max(0, m.likes - 1); action = "unliked"
    else:
        db.session.add(Like(user_id=uid, moment_id=m.id)); m.likes += 1; action = "liked"
    db.session.commit()
    return jsonify({"ok": 1, "likes": m.likes, "action": action})


@app.route('/api/moments/<int:moment_id>/comment', methods=['POST'])
@login_required
def add_comment(moment_id):
    uid, content = session['user_id'], request.form.get('content', '').strip()
    if content: db.session.add(
        Comment(user_id=uid, moment_id=moment_id, content=content)); db.session.commit(); return jsonify({"ok": 1})
    return jsonify({"ok": 0, "error": "内容不能为空"})


@app.route('/api/moments/<int:moment_id>/favorite', methods=['POST'])
@login_required
def toggle_favorite(moment_id):
    uid, m = session['user_id'], db.session.get(Moment, moment_id)
    if not m: return jsonify({"error": "not found"}), 404
    existing_fav = Favorite.query.filter_by(user_id=uid, moment_id=m.id).first()
    if existing_fav:
        db.session.delete(existing_fav); action = "unfavorited"
    else:
        db.session.add(Favorite(user_id=uid, moment_id=m.id)); action = "favorited"
    db.session.commit()
    return jsonify({"ok": 1, "action": action})


@app.route('/api/favorites', methods=['GET'])
@login_required
def get_favorites():
    uid = session['user_id']
    favs = Favorite.query.filter_by(user_id=uid).order_by(Favorite.date_favorited.desc()).all()
    moments_dict = {m.id: m for m in Moment.query.filter(Moment.id.in_([f.moment_id for f in favs])).all()}
    res = [{"id": m.id, "user": (u := db.session.get(User, m.user_id)).nickname if u else "?",
            "avatar": u.avatar if u else None,
            "time": m.date_posted.replace(tzinfo=timezone.utc).astimezone(tz=None).strftime('%m-%d %H:%M'),
            "content": m.content, "image": m.image_path} for m in
           [moments_dict[f.moment_id] for f in favs if f.moment_id in moments_dict]]
    return jsonify(res)


# ==========================================
# 匹配与交错日记引擎 API
# ==========================================
@app.route('/api/diaries', methods=['GET', 'POST'])
@login_required
def handle_diaries():
    uid = session['user_id']
    if request.method == 'POST':
        diary = Diary(user_id=uid, content=request.form.get('content', ''))
        file = request.files.get('image')
        if file and allowed_file(file.filename):
            save_name = f"diary_{datetime.now().strftime('%Y%m%d%H%M%S')}_{secure_filename(file.filename)}"
            compress_and_save_image(file, os.path.join(app.config['UPLOAD_FOLDER'], save_name), max_width=1080,
                                    quality=80)
            diary.image_path = save_name
        db.session.add(diary);
        db.session.commit()
        return jsonify({"ok": 1})
    else:
        diaries = Diary.query.filter_by(user_id=uid).order_by(Diary.date_posted.desc()).all()
        res = [{"id": d.id, "content": d.content, "image": d.image_path,
                "date": d.date_posted.replace(tzinfo=timezone.utc).astimezone(tz=None).strftime('%Y-%m-%d'),
                "time": d.date_posted.replace(tzinfo=timezone.utc).astimezone(tz=None).strftime('%H:%M')} for d in
               diaries]
        return jsonify(res)


@app.route('/api/diaries/<int:diary_id>', methods=['DELETE'])
@login_required
def delete_diary(diary_id):
    uid = session['user_id']
    d = db.session.get(Diary, diary_id)
    if d and d.user_id == uid:
        db.session.delete(d);
        db.session.commit()
        return jsonify({"ok": 1})
    return jsonify({"ok": 0})


@app.route('/api/diary/<int:diary_id>/share', methods=['POST'])
@login_required
def share_diary_to_moment(diary_id):
    uid = session['user_id']
    diary = db.session.get(Diary, diary_id)
    if diary and diary.user_id == uid:
        m = Moment(user_id=uid, content=diary.content, image_path=diary.image_path)
        db.session.add(m);
        db.session.commit()
        return jsonify({"ok": 1})
    return jsonify({"ok": 0, "error": "日记不存在或无权限"}), 403


@app.route('/api/start_match', methods=['POST'])
@login_required
def start_match():
    uid, user, data = session['user_id'], db.session.get(User, session['user_id']), request.json
    user.province, target_region, target_attr, target_gender = data.get('province'), data.get('target_region',
                                                                                              'none'), data.get(
        'target_attr', 'none'), data.get('target_gender', 'none')
    if not user.is_vip and not user.is_admin and (
            target_region != 'none' or target_attr != 'none' or target_gender != 'none'): return jsonify(
        {"status": "error", "message": "非会员只能进行随缘匹配"})
    user.is_matching, user.matched_with_id = True, None;
    db.session.commit()
    query = User.query.filter(User.is_matching == True, User.id != uid)
    if target_region == 'same_province': query = query.filter(User.province == user.province)
    if target_gender != 'none': query = query.filter(User.gender == target_gender)
    if target_attr != 'none': query = query.filter(User.self_attribute == target_attr)  # 匹配别人的自我属性
    target = query.first()
    if target:
        user.is_matching, target.is_matching, user.matched_with_id, target.matched_with_id = False, False, target.id, user.id
        msg = Message(user_id=target.id, receiver_id=user.id, content="✨ 灵魂匹配成功！我在这里，快来打个招呼吧~")
        db.session.add(msg);
        db.session.commit()
        socketio.emit('new_message', format_message(msg, target), room=f"user_{user.id}")
        return jsonify(
            {"status": "success", "peer_id": target.id, "peer_name": target.nickname, "peer_avatar": target.avatar})
    return jsonify({"status": "searching"})


@app.route('/api/check_match_status')
@login_required
def check_match_status():
    user = db.session.get(User, session['user_id'])
    if not user.is_matching and user.matched_with_id:
        peer = db.session.get(User, user.matched_with_id)
        if peer: return jsonify(
            {"status": "matched", "peer_id": peer.id, "peer_name": peer.nickname, "peer_avatar": peer.avatar})
    return jsonify({"status": "searching"})


@app.route('/api/stop_match', methods=['POST'])
@login_required
def stop_match():
    user = db.session.get(User, session['user_id'])
    if user: user.is_matching, user.matched_with_id = False, None; db.session.commit()
    return jsonify({"ok": 1})


@app.route('/api/leave_match', methods=['POST'])
@login_required
def leave_match():
    uid, peer_id = session['user_id'], request.json.get('peer_id')
    if peer_id:
        user, peer = db.session.get(User, uid), db.session.get(User, peer_id)
        user.is_matching, user.matched_with_id = False, None
        if peer and peer.matched_with_id == uid: peer.is_matching, peer.matched_with_id = False, None
        msg = Message(user_id=uid, receiver_id=peer_id, content="⚠️ 匹配会话已结束", file_type='system')
        db.session.add(msg);
        db.session.commit()
        msg_dict = format_message(msg, user)
        socketio.emit('new_message', msg_dict, room=f"user_{peer_id}");
        socketio.emit('new_message', msg_dict, room=f"user_{uid}")
        return jsonify({"ok": 1})
    return jsonify({"ok": 0})


@app.route('/api/diary_exchange/random', methods=['POST'])
@login_required
def random_diary_exchange():
    uid, user = session['user_id'], db.session.get(User, session['user_id'])
    target_gender = '女' if user.gender == '男' else '男'
    user.is_diary_matching = True;
    db.session.commit()
    target = User.query.filter(User.is_diary_matching == True, User.id != uid, User.gender == target_gender).first()
    if target:
        user.is_diary_matching = False;
        target.is_diary_matching = False
        exchange = DiaryExchange(user1_id=uid, user2_id=target.id, status='active', exchange_type='random')
        db.session.add(exchange)
        msg1 = Message(user_id=target.id, receiver_id=uid,
                       content="📔 我们的日记交换开始了，去【一日】里看看我过去的故事吧！", file_type='system')
        msg2 = Message(user_id=uid, receiver_id=target.id,
                       content="📔 我们的日记交换开始了，去【一日】里看看我过去的故事吧！", file_type='system')
        db.session.add_all([msg1, msg2]);
        db.session.commit()
        return jsonify({"status": "success", "peer_id": target.id, "peer_name": target.nickname})
    return jsonify({"status": "searching"})


@app.route('/api/diary_exchange/stop_random', methods=['POST'])
@login_required
def stop_random_diary():
    user = db.session.get(User, session['user_id'])
    if user: user.is_diary_matching = False; db.session.commit()
    return jsonify({"ok": 1})


@app.route('/api/diary_exchange/check_random', methods=['GET'])
@login_required
def check_random_diary():
    uid, user = session['user_id'], db.session.get(User, session['user_id'])
    if not user.is_diary_matching:
        recent_ex = DiaryExchange.query.filter(or_(DiaryExchange.user1_id == uid, DiaryExchange.user2_id == uid),
                                               DiaryExchange.exchange_type == 'random',
                                               DiaryExchange.status == 'active').order_by(
            DiaryExchange.start_date.desc()).first()
        if recent_ex and (now_utc() - recent_ex.start_date.replace(tzinfo=timezone.utc)).total_seconds() < 15:
            peer_id = recent_ex.user2_id if recent_ex.user1_id == uid else recent_ex.user1_id
            peer = db.session.get(User, peer_id)
            return jsonify({"status": "matched", "peer_id": peer_id, "peer_name": peer.nickname if peer else "未知"})
    return jsonify({"status": "searching"})


@app.route('/api/diary_exchange/invite/<int:friend_id>', methods=['POST'])
@login_required
def invite_diary_exchange(friend_id):
    uid = session['user_id']
    is_friend = Friendship.query.filter(((Friendship.user_id == uid) & (Friendship.friend_id == friend_id)) | (
                (Friendship.user_id == friend_id) & (Friendship.friend_id == uid)),
                                        Friendship.status == 'accepted').first()
    if not is_friend: return jsonify({"ok": 0, "error": "只能邀请好友交换日记"})
    existing = DiaryExchange.query.filter(((DiaryExchange.user1_id == uid) & (DiaryExchange.user2_id == friend_id)) | (
                (DiaryExchange.user1_id == friend_id) & (DiaryExchange.user2_id == uid)),
                                          DiaryExchange.status.in_(['pending', 'active'])).first()
    if existing: return jsonify({"ok": 0, "error": "已经存在交换关系或已发送邀请"})
    exchange = DiaryExchange(user1_id=uid, user2_id=friend_id, status='pending', exchange_type='targeted')
    db.session.add(exchange)
    msg = Message(user_id=uid, receiver_id=friend_id, content="📔 我向你发起了日记交换邀请，去【一日】的【交换空间】看看吧！")
    db.session.add(msg);
    db.session.commit()
    socketio.emit('new_message', format_message(msg, db.session.get(User, uid)), room=f"user_{friend_id}")
    return jsonify({"ok": 1})


@app.route('/api/diary_exchange/handle_invite', methods=['POST'])
@login_required
def handle_diary_invite():
    uid, ex_id, action = session['user_id'], request.json.get('exchange_id'), request.json.get('action')
    ex = db.session.get(DiaryExchange, ex_id)
    if ex and ex.user2_id == uid and ex.status == 'pending':
        if action == 'accept':
            ex.status, ex.start_date = 'active', now_utc()
            msg = Message(user_id=uid, receiver_id=ex.user1_id,
                          content="📔 我接受了你的日记交换，我们可以在【一日】里看到彼此的日记啦！")
            db.session.add(msg)
        else:
            db.session.delete(ex)
        db.session.commit()
        return jsonify({"ok": 1})
    return jsonify({"ok": 0})


@app.route('/api/diary_exchange/list', methods=['GET'])
@login_required
def list_diary_exchanges():
    uid = session['user_id']
    exchanges = DiaryExchange.query.filter(or_(DiaryExchange.user1_id == uid, DiaryExchange.user2_id == uid)).order_by(
        DiaryExchange.start_date.desc()).all()
    res_active, res_pending = [], []
    for ex in exchanges:
        peer_id = ex.user2_id if ex.user1_id == uid else ex.user1_id
        peer = db.session.get(User, peer_id)
        if not peer: continue
        days_passed = (now_utc() - ex.start_date.replace(tzinfo=timezone.utc)).days
        data = {"exchange_id": ex.id, "peer_id": peer.id, "peer_name": peer.nickname, "peer_avatar": peer.avatar,
                "type": ex.exchange_type,
                "start_date": ex.start_date.replace(tzinfo=timezone.utc).astimezone(tz=None).strftime('%Y-%m-%d'),
                "unlocked_count": 5 + max(0, days_passed), "is_requester": ex.user1_id == uid}
        if ex.status == 'active':
            res_active.append(data)
        elif ex.status == 'pending' and ex.user2_id == uid:
            res_pending.append(data)
    return jsonify({"active": res_active, "pending": res_pending})


@app.route('/api/diary_exchange/<int:ex_id>', methods=['DELETE'])
@login_required
def cancel_diary_exchange(ex_id):
    uid, ex = session['user_id'], db.session.get(DiaryExchange, ex_id)
    if ex and (ex.user1_id == uid or ex.user2_id == uid):
        db.session.delete(ex);
        db.session.commit()
        return jsonify({"ok": 1})
    return jsonify({"ok": 0})


@app.route('/api/diary_exchange/timeline/<int:ex_id>', methods=['GET'])
@login_required
def get_diary_timeline(ex_id):
    uid = session['user_id']
    ex = db.session.get(DiaryExchange, ex_id)
    if not ex or (ex.user1_id != uid and ex.user2_id != uid) or ex.status != 'active': return jsonify(
        {"error": "Unauthorized"}), 403

    peer_id = ex.user2_id if ex.user1_id == uid else ex.user1_id
    peer_user = db.session.get(User, peer_id)

    days_passed = (now_utc() - ex.start_date.replace(tzinfo=timezone.utc)).days
    allowed_count = 5 + max(0, days_passed)

    my_diaries = Diary.query.filter_by(user_id=uid).all()
    peer_diaries = Diary.query.filter_by(user_id=peer_id).order_by(Diary.date_posted.desc()).limit(allowed_count).all()
    total_peer_diaries = Diary.query.filter_by(user_id=peer_id).count()
    has_more = total_peer_diaries > allowed_count

    combined = [{"id": d.id, "content": d.content, "image": d.image_path,
                 "date": d.date_posted.replace(tzinfo=timezone.utc).astimezone(tz=None).strftime('%Y-%m-%d %H:%M'),
                 "raw_time": d.date_posted.timestamp(), "is_mine": True} for d in my_diaries]
    combined += [{"id": d.id, "content": d.content, "image": d.image_path,
                  "date": d.date_posted.replace(tzinfo=timezone.utc).astimezone(tz=None).strftime('%Y-%m-%d %H:%M'),
                  "raw_time": d.date_posted.timestamp(), "is_mine": False} for d in peer_diaries]
    combined.sort(key=lambda x: x["raw_time"], reverse=True)

    return jsonify(
        {"timeline": combined, "peer_name": peer_user.nickname, "peer_avatar": peer_user.avatar, "has_more": has_more})


if __name__ == '__main__':
    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
    socketio.run(app, host='0.0.0.0', port=5000, debug=True)