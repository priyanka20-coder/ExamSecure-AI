import os, io, csv, base64, time, math
from collections import deque
from itertools import combinations
from ultralytics import YOLO
from datetime import datetime, timezone
from functools import wraps
from pathlib import Path

import cv2
import numpy as np
from bson import ObjectId
from dotenv import load_dotenv
from flask import Flask, render_template, request, jsonify, redirect, url_for, session, send_file, abort
from pymongo import MongoClient, DESCENDING
from pymongo.errors import PyMongoError
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

load_dotenv()
ROOT=Path(__file__).resolve().parent
app=Flask(__name__)
app.secret_key=os.getenv('FLASK_SECRET_KEY','change-this-development-secret-before-deployment')
# Video upload ke liye limit badi hai; baaki sab requests ko neeche 5 MB tak limit kiya hai
MAX_UPLOAD_BYTES=500*1024*1024
app.config['MAX_CONTENT_LENGTH']=MAX_UPLOAD_BYTES
MONGO_URI=os.getenv('MONGO_URI','mongodb://127.0.0.1:27017/')
DB_NAME=os.getenv('MONGO_DB','examsecure_ai')
client=MongoClient(MONGO_URI,serverSelectionTimeoutMS=3000)
db=client[DB_NAME]
users=db.users; events=db.events; exams=db.exams; settings=db.settings
CASCADE=cv2.CascadeClassifier(cv2.data.haarcascades+'haarcascade_frontalface_default.xml')
last_event_times={}

# ---------------- AI settings ----------------
yolo_model = None          # person / phone / book / laptop
pose_model = None          # body keypoints (head turn, hands)
custom_model = None        # optional: models/exam_custom.pt (chit, paper, cheat sheet...)
CUSTOM_MODEL_PATH = ROOT / 'models' / 'exam_custom.pt'

demo_event_times = {}      # (camera:kind) -> last saved time (30 sec dedupe)
event_history = {}         # (camera, kind) -> last few frames me mila ya nahi

# Multiple Person alert tab aayega jab people count is number se ZYADA ho.
# Hall camera (jisme bahut students hote hain) ke liye isse badha do, jaise 15.
MULTI_PERSON_LIMIT = 1
SIDE_TURN_RATIO = 0.35     # nose, shoulder-center se itna side me ho to "chehra mud gaya"
NEIGHBOR_RANGE = 2.5       # neighbour kitni dur tak (person width ke multiple me)
HAND_CLOSE_RATIO = 0.35    # do students ke haath itne paas aaye to "pass karna"
OBJECT_CLASSES = ('book', 'laptop')
ALL_KINDS = (
    'Multiple Person', 'Phone Detected', 'Unauthorized Object',
    'Students Interacting', 'Suspicious Head Movement', 'Possible Object Passing'
)

# ---------------- Videos (built-in + uploaded) ----------------
BUILTIN_VIDEOS = {
    'classroom': ('classroom video.mp4', 'Camera 1 (Hall B)'),
    'cheating': ('cheating video.mp4', 'Camera 2 (Hall A)')
}
UPLOAD_DIR = ROOT / 'videos' / 'uploads'
ALLOWED_VIDEO_EXT = {'.mp4', '.webm', '.mov', '.m4v'}


def list_videos():
    items = [{'id': k, 'label': v[1]} for k, v in BUILTIN_VIDEOS.items()]
    if UPLOAD_DIR.is_dir():
        files = [p for p in UPLOAD_DIR.iterdir()
                 if p.is_file() and p.suffix.lower() in ALLOWED_VIDEO_EXT]
        for p in sorted(files, key=lambda p: p.stat().st_mtime):
            items.append({'id': 'up_' + p.name, 'label': 'Uploaded: ' + p.name.split('_', 1)[-1]})
    return items


def resolve_video(video_id):
    video_id = str(video_id or '')
    if video_id in BUILTIN_VIDEOS:
        path = ROOT / 'videos' / BUILTIN_VIDEOS[video_id][0]
    elif video_id.startswith('up_'):
        path = UPLOAD_DIR / Path(video_id[3:]).name
        if path.suffix.lower() not in ALLOWED_VIDEO_EXT:
            return None
    else:
        return None
    return path if path.is_file() else None


def video_label(video_id):
    for v in list_videos():
        if v['id'] == video_id:
            return v['label']
    return video_id


# ---------------- Models ----------------
def get_yolo_model():
    global yolo_model
    if yolo_model is None:
        yolo_model = YOLO("yolov8n.pt")
    return yolo_model


def get_pose_model():
    global pose_model
    if pose_model is None:
        pose_model = YOLO("yolov8n-pose.pt")
    return pose_model


def get_custom_model():
    global custom_model
    if custom_model is None and CUSTOM_MODEL_PATH.is_file():
        custom_model = YOLO(str(CUSTOM_MODEL_PATH))
    return custom_model


# ---------------- Behaviour analysis (pose keypoints) ----------------
# COCO keypoints: 0 nose, 1/2 eyes, 5/6 shoulders, 9/10 wrists
SIDE_TURN_RATIO = 0.25     # nose, shoulder-center se itna side me ho to "chehra mud gaya"
NEIGHBOR_RANGE = 3.0       # neighbour kitni dur tak (person width ke multiple me)
HAND_CLOSE_RATIO = 0.35    # do students ke haath itne paas aaye to "pass karna"
REACH_HORIZ_RATIO = 1.0    # haath shoulder-center se itna side me phaila ho (shoulder width ke multiple me)
REACH_DIST_RATIO = 1.6     # aur itna door ho to "haath badhaya"
OBJECT_CLASSES = ('book', 'laptop')
OBJECT_MIN_CONF = 0.60     # table/paper ko book samajhne wale false alerts kam karne ke liye
KP_OK = 0.4                # keypoint ka minimum confidence


def head_turn(p):
    """(turned, direction) return karta hai. direction: -1 left, +1 right, 0 unknown."""
    kp, c = p['kp'], p['c']
    if c[0] < KP_OK:
        return False, 0

    if c[5] >= KP_OK and c[6] >= KP_OK:
        sw = abs(kp[5][0] - kp[6][0])
        if sw >= 8:
            off = (kp[0][0] - (kp[5][0] + kp[6][0]) / 2) / sw
            if off > SIDE_TURN_RATIO:
                return True, 1
            if off < -SIDE_TURN_RATIO:
                return True, -1

    # Shoulder se pakad me na aaye to aankh-naak se check
    le, re = c[1] >= KP_OK, c[2] >= KP_OK
    if le and re:
        dl = abs(kp[0][0] - kp[1][0])
        dr = abs(kp[0][0] - kp[2][0])
        big = max(dl, dr)
        if big >= 4 and min(dl, dr) / big < 0.3:
            return True, 0
    elif le != re:
        return True, 0   # sirf ek aankh dikh rahi = side profile

    return False, 0


def neighbor_in_direction(p, people, direction):
    x1, y1, x2, y2 = p['box']
    w, h = x2 - x1, y2 - y1
    cx, cy = (x1 + x2) / 2, (y1 + y2) / 2

    for q in people:
        if q is p:
            continue
        qx = (q['box'][0] + q['box'][2]) / 2
        qy = (q['box'][1] + q['box'][3]) / 2
        if abs(qy - cy) >= h:
            continue
        dx = qx - cx
        if direction == 0:
            if abs(dx) < NEIGHBOR_RANGE * w:
                return q
        elif 0 < dx * direction < NEIGHBOR_RANGE * w:
            return q
    return None


def hands_close(a, b):
    ref = min(a['box'][2] - a['box'][0], b['box'][2] - b['box'][0])
    for i in (9, 10):
        if a['c'][i] < KP_OK:
            continue
        for j in (9, 10):
            if b['c'][j] < KP_OK:
                continue
            if math.hypot(*(a['kp'][i] - b['kp'][j])) < HAND_CLOSE_RATIO * ref:
                return True
    return False


def reaching_toward(p, people):
    """Agar p ka haath poora phaila hai aur dusre student ke body area me pahunch gaya, to wo student return karta hai."""
    kp, c = p['kp'], p['c']
    if c[5] < KP_OK or c[6] < KP_OK:
        return None

    sw = abs(kp[5][0] - kp[6][0])
    if sw < 8:
        return None

    mid_x = (kp[5][0] + kp[6][0]) / 2
    mid_y = (kp[5][1] + kp[6][1]) / 2

    for i in (9, 10):
        if c[i] < KP_OK:
            continue
        wx, wy = float(kp[i][0]), float(kp[i][1])

        if abs(wx - mid_x) < REACH_HORIZ_RATIO * sw:
            continue
        if math.hypot(wx - mid_x, wy - mid_y) < REACH_DIST_RATIO * sw:
            continue

        for q in people:
            if q is p:
                continue
            qx1, qy1, qx2, qy2 = q['box']
            m = 0.15 * (qx2 - qx1)
            if qx1 - m <= wx <= qx2 + m and qy1 <= wy <= qy2:
                return q
    return None


def unique_boxes(persons):
    seen, out = set(), []
    for p in persons:
        b = tuple(int(v) for v in p['box'])
        if b not in seen:
            seen.add(b)
            out.append(b)
    return out


def analyze_behaviors(frame):
    """Return: (out, debug)
    out = {kind: {'detail': str, 'boxes': [(x1,y1,x2,y2), ...]}}
    """
    frame_h = frame.shape[0]
    res = get_pose_model().predict(source=frame, imgsz=800, conf=0.30, verbose=False)

    people = []
    for r in res:
        if r.keypoints is None or r.boxes is None or len(r.boxes) == 0:
            continue
        kps = r.keypoints.xy.cpu().numpy()
        confs = (r.keypoints.conf.cpu().numpy()
                 if r.keypoints.conf is not None else np.ones((len(kps), 17)))
        boxes = r.boxes.xyxy.cpu().numpy()

        for i in range(len(kps)):
            x1, y1, x2, y2 = [float(v) for v in boxes[i]]
            if (y2 - y1) < max(40, 0.06 * frame_h):   # bahut chhote/door ke log skip
                continue
            people.append({'box': (x1, y1, x2, y2), 'kp': kps[i], 'c': confs[i]})

    interacting, solo, passing = [], [], []
    turned_count = 0

    for p in people:
        turned, direction = head_turn(p)
        if not turned:
            continue
        turned_count += 1
        q = neighbor_in_direction(p, people, direction)
        if q is not None:
            interacting.extend([p, q])
        else:
            solo.append(p)

    for a, b in combinations(people, 2):
        if hands_close(a, b):
            passing.extend([a, b])

    reach_count = 0
    for p in people:
        q = reaching_toward(p, people)
        if q is not None:
            reach_count += 1
            passing.extend([p, q])

    out = {}
    if interacting:
        out['Students Interacting'] = {
            'detail': 'Student(s) turned toward a neighbour (possible talking / communication)',
            'boxes': unique_boxes(interacting)
        }
    if solo:
        out['Suspicious Head Movement'] = {
            'detail': f'{len(solo)} student(s) looking sideways',
            'boxes': unique_boxes(solo)
        }
    if passing:
        out['Possible Object Passing'] = {
            'detail': 'Student reaching toward / hands close to another student (possible passing of chit / paper)',
            'boxes': unique_boxes(passing)
        }

    debug = {'pose_people': len(people), 'turned': turned_count, 'reach': reach_count}
    return out, debug


def confirmed(camera, kind, present, need=2, window=3):
    """Flicker se bachne ke liye: pichhle 3 frames me se `need` me mila ho to hi alert."""
    h = event_history.setdefault((camera, kind), deque(maxlen=window))
    h.append(bool(present))
    return sum(h) >= need


def now(): return datetime.now(timezone.utc)
def json_event(doc):
    doc['_id']=str(doc['_id'])
    created=doc.get('created_at') or now()
    # MongoDB naive datetime deta hai (UTC). Timezone add karte hain taaki browser time sahi dikhaye.
    if created.tzinfo is None:
        created=created.replace(tzinfo=timezone.utc)
    doc['created_at']=created.isoformat()
    return doc

def login_required(role=None):
    def deco(fn):
        @wraps(fn)
        def wrapped(*a,**kw):
            if not session.get('user_id'): return redirect(url_for('index'))
            if role and session.get('role')!=role: return abort(403)
            return fn(*a,**kw)
        return wrapped
    return deco

def create_event(kind, details, student=None, evidence=None, seat='—'):
    doc={'type':kind,'details':details,'student_name':student or 'Unknown','seat':seat,'status':'Pending','created_at':now(),'evidence':evidence}
    events.insert_one(doc)
    return doc


@app.before_request
def limit_request_size():
    # Sirf video upload route ko badi request allowed hai
    if request.path != '/api/admin/upload-video' and (request.content_length or 0) > 5 * 1024 * 1024:
        return jsonify(error='Request too large'), 413


@app.errorhandler(413)
def too_large(_e):
    return jsonify(error='File too large (max 500 MB)'), 413


# ---------------- Video APIs ----------------
@app.get('/api/admin/videos')
@login_required('admin')
def api_videos():
    return jsonify(list_videos())


@app.post('/api/admin/upload-video')
@login_required('admin')
def upload_video():
    f = request.files.get('video')

    if not f or not f.filename:
        return jsonify(error='No video selected'), 400

    ext = Path(f.filename).suffix.lower()
    if ext not in ALLOWED_VIDEO_EXT:
        return jsonify(error='Only mp4, webm, mov or m4v videos are allowed'), 400

    safe = secure_filename(Path(f.filename).stem) or 'video'
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    name = f'{int(time.time())}_{safe}{ext}'
    f.save(UPLOAD_DIR / name)

    return jsonify(message='Video uploaded', id='up_' + name, videos=list_videos())


# ---------------- AI detection ----------------
@app.post('/api/admin/demo-detect')
@login_required('admin')
def demo_detect():
    data = request.get_json(silent=True) or {}

    raw = data.get('image', '')
    camera = str(data.get('camera', 'classroom'))

    if resolve_video(camera) is None:
        return jsonify(error='Invalid camera selection'), 400

    if ',' in raw:
        raw = raw.split(',', 1)[1]

    try:
        image_bytes = base64.b64decode(raw, validate=True)

        if len(image_bytes) > 2 * 1024 * 1024:
            return jsonify(error='Frame is too large'), 413

        frame = cv2.imdecode(
            np.frombuffer(image_bytes, np.uint8),
            cv2.IMREAD_COLOR
        )

        if frame is None:
            raise ValueError('Invalid image')

    except Exception:
        return jsonify(error='Invalid video frame'), 400

    try:
        model = get_yolo_model()
        frame_h, frame_w = frame.shape[:2]
        label = video_label(camera)

        def norm(b):
            return [round(b[0] / frame_w, 4), round(b[1] / frame_h, 4),
                    round(b[2] / frame_w, 4), round(b[3] / frame_h, 4)]

        results = model.predict(source=frame, imgsz=800, conf=0.25, verbose=False)

        detections = []
        draw_boxes = []      # evidence image par person / phone boxes
        person_count = 0
        phone_boxes = []
        object_hits = []     # (name, box) -> sirf alert ke liye, raw box screen par nahi dikhayenge

        for result in results:
            for box in result.boxes:
                class_name = model.names[int(box.cls[0])]
                confidence = float(box.conf[0])
                bb = tuple(int(v) for v in box.xyxy[0].tolist())

                if class_name == 'person':
                    if confidence < 0.40:
                        continue
                    person_count += 1
                elif class_name == 'cell phone':
                    phone_boxes.append(bb)
                elif class_name in OBJECT_CLASSES:
                    # table / paper ko book-laptop samajhne wale false alerts rokne ke liye high confidence
                    if confidence >= OBJECT_MIN_CONF:
                        object_hits.append((class_name, bb))
                    continue
                else:
                    continue

                draw_boxes.append((class_name, round(confidence * 100, 1), bb))
                detections.append({
                    'name': class_name,
                    'confidence': round(confidence * 100, 1),
                    'box': norm(bb)
                })

        # Optional custom model (chit / paper / cheat sheet etc.)
        try:
            custom = get_custom_model()
            if custom is not None:
                for r in custom.predict(source=frame, imgsz=800, conf=0.35, verbose=False):
                    for box in r.boxes:
                        cname = custom.names[int(box.cls[0])]
                        bb = tuple(int(v) for v in box.xyxy[0].tolist())
                        object_hits.append((cname, bb))
        except Exception:
            app.logger.exception('Custom model failed')

        # Body-pose behaviours. Fail ho to baaki detection na ruke.
        behaviors, pose_debug = {}, {}
        try:
            behaviors, pose_debug = analyze_behaviors(frame)
        except Exception:
            app.logger.exception('Pose analysis failed')

        candidates = {}

        if person_count > MULTI_PERSON_LIMIT:
            candidates['Multiple Person'] = {
                'detail': f'{person_count} people detected in {label}.',
                'boxes': []
            }

        # Phone / objects = sirf review alert, cheating ka proof nahi
        if phone_boxes:
            candidates['Phone Detected'] = {
                'detail': f'Cell phone detected in {label}. Review required.',
                'boxes': phone_boxes
            }

        if object_hits:
            names = ', '.join(sorted({n for n, _ in object_hits}))
            candidates['Unauthorized Object'] = {
                'detail': f'{names} detected in {label}. Review required.',
                'boxes': [b for _, b in object_hits]
            }

        for kind, info in behaviors.items():
            candidates[kind] = {
                'detail': f"{info['detail']} in {label}. Review required.",
                'boxes': info['boxes']
            }

        current = time.time()
        created = []
        new_alerts = []

        for kind in ALL_KINDS:
            cand = candidates.get(kind)
            need = 1 if kind == 'Multiple Person' else 2
            ok = confirmed(camera, kind, cand is not None, need=need)

            if cand is None or not ok:
                continue

            # Confirmed boxes live video par amber me dikhenge (phone ka red box pehle se hai)
            if kind not in ('Multiple Person', 'Phone Detected'):
                for b in cand['boxes']:
                    detections.append({
                        'name': 'review', 'label': kind,
                        'confidence': 0, 'box': norm(b)
                    })

            # Same alert har frame par save na ho
            key = f'{camera}:{kind}'
            if current - demo_event_times.get(key, 0) < 30:
                continue

            annotated = frame.copy()
            for name, conf, (bx1, by1, bx2, by2) in draw_boxes:
                color = (0, 200, 0) if name == 'person' else (0, 0, 255)
                cv2.rectangle(annotated, (bx1, by1), (bx2, by2), color, 2)
                cv2.putText(annotated, f'{name} {conf}%', (bx1, max(by1 - 6, 12)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1, cv2.LINE_AA)
            for (bx1, by1, bx2, by2) in cand['boxes']:
                cv2.rectangle(annotated, (bx1, by1), (bx2, by2), (0, 140, 255), 3)
                cv2.putText(annotated, kind, (bx1, max(by1 - 8, 14)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 140, 255), 2, cv2.LINE_AA)

            ok_img, encoded = cv2.imencode('.jpg', annotated)
            evidence_name = None

            if ok_img:
                evidence_dir = ROOT / 'evidence'
                evidence_dir.mkdir(parents=True, exist_ok=True)
                evidence_name = f'{int(current * 1000)}_{kind.replace(" ", "")}.jpg'
                (evidence_dir / evidence_name).write_bytes(encoded.tobytes())

            create_event(
                kind,
                cand['detail'],
                student='Demo Video',
                evidence=evidence_name,
                seat=label
            )

            demo_event_times[key] = current
            created.append(kind)
            new_alerts.append({
                'type': kind,
                'detail': cand['detail'],
                'evidence': evidence_name,
                'time': now().isoformat()
            })

        app.logger.info(
            f'[{camera}] persons={person_count} pose={pose_debug} '
            f'signals={list(candidates.keys())} saved={created}'
        )

        return jsonify(
            success=True,
            camera=camera,
            person_count=person_count,
            detections=detections,
            alerts=created,
            new_alerts=new_alerts
        )

    except Exception:
        app.logger.exception('AI detection failed')
        return jsonify(error='AI detection failed. Check server logs.'), 500

@app.get('/')
def index():
    if session.get('role')=='admin': return redirect(url_for('admin_dashboard'))
    if session.get('role')=='student': return redirect(url_for('student_exam'))
    return render_template('index.html')

@app.get('/setup-admin')
def setup_admin():
    if users.count_documents({'role':'admin'},limit=1): return 'Admin already exists. <a href="/">Go to login</a>',403
    return render_template('setup_admin.html')

@app.post('/api/setup-admin')
def api_setup_admin():
    if users.count_documents({'role':'admin'},limit=1): return jsonify(error='Admin already configured'),409
    data=request.get_json(silent=True) or {}
    username=(data.get('username') or '').strip(); password=data.get('password') or ''; key=data.get('setup_key') or ''
    if not username or len(password)<8: return jsonify(error='Username required and password must be at least 8 characters.'),400
    if key != os.getenv('ADMIN_SETUP_KEY','examsecure-first-admin-setup'): return jsonify(error='Invalid setup key'),403
    users.insert_one({'username':username,'password_hash':generate_password_hash(password),'role':'admin','created_at':now()})
    return jsonify(message='Admin created. You can now sign in.')

@app.post('/api/login')
def api_login():
    data=request.get_json(silent=True) or {}; username=(data.get('username') or '').strip(); password=data.get('password') or ''; role=data.get('role','admin')
    user=users.find_one({'username':username,'role':role})
    if not user or not check_password_hash(user['password_hash'],password): return jsonify(error='Invalid username or password.'),401
    session.clear(); session['user_id']=str(user['_id']); session['username']=user['username']; session['role']=user['role']
    return jsonify(redirect=url_for('admin_dashboard' if role=='admin' else 'student_exam'))

@app.post('/api/student/register')
def api_student_register():
    data=request.get_json(silent=True) or {}; username=(data.get('username') or '').strip(); password=data.get('password') or ''; full_name=(data.get('full_name') or '').strip(); student_id=(data.get('student_id') or '').strip()
    if not all([username,password,full_name,student_id]) or len(password)<8: return jsonify(error='Fill all fields; password must be at least 8 characters.'),400
    if users.find_one({
        'role': 'student',
        '$or': [
            {'username': username},
            {'student_id': student_id}
        ]
    }):
        return jsonify(error='Username or student ID already exists.'),409
    users.insert_one({'username':username,'password_hash':generate_password_hash(password),'role':'student','full_name':full_name,'student_id':student_id,'created_at':now()})
    return jsonify(message='Student account created. Please log in.')

@app.post('/logout')
def logout(): session.clear(); return redirect(url_for('index'))

@app.get('/admin')
@login_required('admin')
def admin_dashboard(): return render_template('dashboard.html',admin_name=session.get('username','Admin'))


@app.get('/demo-video/<video_name>')
@login_required('admin')
def demo_video(video_name):
    video_path = resolve_video(video_name)

    if video_path is None:
        abort(404, description='Video not found')

    mimetype = 'video/webm' if video_path.suffix.lower() == '.webm' else 'video/mp4'

    return send_file(
        video_path,
        mimetype=mimetype,
        conditional=True
    )

@app.get('/student-login')
def student_login(): return render_template('student_login.html')

@app.get('/student-register')
def student_register(): return render_template('student_register.html')

@app.get('/student-exam')
@login_required('student')
def student_exam(): return render_template('student_exam.html',student_name=session.get('username'))

@app.get('/api/admin/summary')
@login_required('admin')
def admin_summary():
    total=users.count_documents({'role':'student'}); pending=events.count_documents({'status':'Pending'}); resolved=events.count_documents({'status':'Resolved'}); total_events=pending+resolved
    active=exams.count_documents({'status':'active'})
    return jsonify(students=total,occupied=min(total,40),seats=40,flagged=total_events,pending=pending,resolved=resolved,active_exams=active)

@app.get('/api/admin/events')
@login_required('admin')
def admin_events():
    docs=list(events.find().sort('created_at',DESCENDING).limit(250)); return jsonify([json_event(d) for d in docs])

@app.post('/api/admin/events/<event_id>/resolve')
@login_required('admin')
def resolve_event(event_id):
    try: result=events.update_one({'_id':ObjectId(event_id)},{'$set':{'status':'Resolved','reviewed_by':session.get('username'),'reviewed_at':now()}})
    except Exception: return jsonify(error='Invalid event id'),400
    return (jsonify(message='Event marked resolved'),200) if result.modified_count else (jsonify(error='Event not found or already resolved'),404)

@app.get('/api/admin/settings')
@login_required('admin')
def get_settings():
    doc=settings.find_one({'_id':'main'}) or {'exam_name':'Mid-term Examination','exam_hall':'Hall B','total_seats':40,'live':True,'movement':True,'objects':True,'seats':True}
    doc.pop('_id',None); return jsonify(doc)

@app.post('/api/admin/settings')
@login_required('admin')
def save_settings():
    data=request.get_json(silent=True) or {}; seats=int(data.get('total_seats',40))
    if not 1<=seats<=500: return jsonify(error='Total seats must be between 1 and 500'),400
    doc={'exam_name':str(data.get('exam_name','Mid-term Examination'))[:120],'exam_hall':str(data.get('exam_hall','Hall B'))[:50],'total_seats':seats,'live':bool(data.get('live')),'movement':bool(data.get('movement')),'objects':bool(data.get('objects')),'seats':bool(data.get('seats')),'updated_at':now()}
    settings.replace_one({'_id':'main'},{'_id':'main',**doc},upsert=True); return jsonify(message='Settings saved in MongoDB.')

@app.post('/api/exam/start')
@login_required('student')
def start_exam():
    user=users.find_one({'_id':ObjectId(session['user_id'])}); exam={'student_id':user['_id'],'student_name':user.get('full_name',user['username']),'student_code':user.get('student_id',''),'status':'active','started_at':now(),'last_seen':now()}
    result=exams.insert_one(exam); session['exam_id']=str(result.inserted_id); return jsonify(message='Exam monitoring started.',exam_id=session['exam_id'])

@app.post('/api/exam/stop')
@login_required('student')
def stop_exam():
    if session.get('exam_id'): exams.update_one({'_id':ObjectId(session['exam_id'])},{'$set':{'status':'completed','ended_at':now()}})
    session.pop('exam_id',None); return jsonify(message='Exam monitoring stopped.')

@app.post('/api/monitor/frame')
@login_required('student')
def monitor_frame():
    if not session.get('exam_id'): return jsonify(error='Start the exam first.'),400
    data=request.get_json(silent=True) or {}; raw=data.get('image','')
    if ',' in raw: raw=raw.split(',',1)[1]
    try:
        frame=cv2.imdecode(np.frombuffer(base64.b64decode(raw),np.uint8),cv2.IMREAD_COLOR)
        if frame is None: raise ValueError()
    except Exception: return jsonify(error='Invalid camera frame.'),400
    gray=cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY); faces=CASCADE.detectMultiScale(gray,scaleFactor=1.15,minNeighbors=5,minSize=(45,45))
    count=len(faces); detected=[]
    for (x,y,w,h) in faces: detected.append({'x':int(x),'y':int(y),'width':int(w),'height':int(h)})
    user=users.find_one({'_id':ObjectId(session['user_id'])}); student=user.get('full_name',user['username']); event_kind=None; detail=''
    if count==0: event_kind='No Face Detected'; detail='No face was visible in the camera frame.'
    elif count>1: event_kind='Multiple Person'; detail=f'{count} faces detected in one camera frame.'
    if event_kind:
        key=f"{session['exam_id']}:{event_kind}"; current=time.time()
        if current-last_event_times.get(key,0)>20:
            ok,encoded=cv2.imencode('.jpg',frame)
            evidence_name=None
            if ok:
                (ROOT/'evidence').mkdir(parents=True,exist_ok=True)
                evidence_name=f"{int(current*1000)}.jpg"; (ROOT/'evidence'/evidence_name).write_bytes(encoded.tobytes())
            create_event(event_kind,detail,student,evidence_name)
            last_event_times[key]=current
    exams.update_one({'_id':ObjectId(session['exam_id'])},{'$set':{'last_seen':now(),'last_face_count':count}})
    return jsonify(face_count=count,faces=detected,status='Monitoring active',events_detected=bool(event_kind))

@app.get('/evidence/<filename>')
@login_required('admin')
def evidence_file(filename):
    safe=Path(filename).name
    path=ROOT/'evidence'/safe
    if not path.exists(): abort(404)
    return send_file(path,mimetype='image/jpeg')

@app.get('/api/admin/export.csv')
@login_required('admin')
def export_csv():
    output=io.StringIO(); writer=csv.writer(output); writer.writerow(['Time','Event type','Student','Seat','Details','Status'])
    for e in events.find().sort('created_at',DESCENDING): writer.writerow([e.get('created_at'),e.get('type'),e.get('student_name'),e.get('seat'),e.get('details'),e.get('status')])
    mem=io.BytesIO(output.getvalue().encode('utf-8-sig')); mem.seek(0); return send_file(mem,mimetype='text/csv',as_attachment=True,download_name='examsecure_events.csv')

@app.get('/health')
def health():
    try: client.admin.command('ping'); return jsonify(status='ok',database=DB_NAME)
    except PyMongoError as e: return jsonify(status='database_error',error=str(e)),503

if __name__=='__main__':
    # Models pehle hi load kar lete hain, taaki pehli video frame par delay na ho.
    try:
        get_yolo_model()
        get_pose_model()
    except Exception as e:
        print('YOLO preload failed (pehli request par dobara try hoga):', e)
    app.run(host='127.0.0.1',port=int(os.getenv('PORT','5000')),debug=os.getenv('FLASK_DEBUG','0')=='1')
    
if __name__ == "__main__":
    app.run()
app = app   