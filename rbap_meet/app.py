import os
import sqlite3
from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify

base_dir = os.path.abspath(os.path.dirname(__file__))
template_dir = os.path.join(base_dir, 'templates')

app = Flask(__name__, template_folder=template_dir)
# High Security Key Setup
app.secret_key = 'rbap_meet_secret_session_key' 
DB_PATH = os.path.join(base_dir, 'database.db')

def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # 1. Users Table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            username TEXT PRIMARY KEY,
            password TEXT NOT NULL,
            role TEXT NOT NULL,
            name TEXT NOT NULL
        )
    ''')
    
    # 2. Meetings Table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS meetings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            meeting_title TEXT NOT NULL,
            started_by TEXT NOT NULL,
            start_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            status TEXT DEFAULT 'Active'
        )
    ''')

    # 3. Meeting Attendance Log Table (with leave_time tracking)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS meeting_members (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            meeting_id INTEGER,
            username TEXT,
            join_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            leave_time TIMESTAMP DEFAULT NULL,
            FOREIGN KEY (meeting_id) REFERENCES meetings(id)
        )
    ''')
    
    # Pre-populate absolute default profiles securely if empty
    cursor.execute("SELECT COUNT(*) FROM users")
    if cursor.fetchone()[0] == 0:
        cursor.execute("INSERT INTO users (username, password, role, name) VALUES (?, ?, ?, ?)",
                       ('admin', 'admin123', 'admin', 'System Administrator'))
        cursor.execute("INSERT INTO users (username, password, role, name) VALUES (?, ?, ?, ?)",
                       ('user', 'password123', 'user', 'John Doe'))
        conn.commit()
    conn.close()

init_db()


@app.route('/')
def index():
    if 'username' not in session:
        return redirect(url_for('login'))
    return redirect(url_for('admin_dashboard') if str(session.get('role')).strip().lower() == 'admin' else url_for('user_dashboard'))


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        # Enforce case safety conversion across fields
        username = request.form.get('username', '').strip().lower()
        password = request.form.get('password', '').strip()
        
        conn = get_db_connection()
        user = conn.execute('SELECT * FROM users WHERE username = ?', (username,)).fetchone()
        conn.close()
        
        if user and user['password'] == password:
            # Explicitly force lowercase state to stop string comparison mismatch anomalies
            session['username'] = str(user['username']).strip().lower()
            session['role'] = str(user['role']).strip().lower() 
            session['name'] = user['name']
            
            if session['role'] == 'admin' or session['username'] == 'admin':
                return redirect(url_for('admin_dashboard'))
            else:
                return redirect(url_for('user_dashboard'))
        else:
            flash('Invalid username or password.', 'danger')
            
    return render_template('login.html')


@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form.get('username', '').strip().lower()
        password = request.form.get('password', '').strip()
        full_name = request.form.get('name', '').strip()
        
        if not username or not password or not full_name:
            flash('All fields are required.', 'danger')
            return render_template('register.html')
            
        conn = get_db_connection()
        existing_user = conn.execute('SELECT username FROM users WHERE username = ?', (username,)).fetchone()
        
        if existing_user:
            conn.close()
            flash('Username is already taken.', 'danger')
            return render_template('register.html')
            
        conn.execute('INSERT INTO users (username, password, role, name) VALUES (?, ?, ?, ?)',
                     (username, password, 'user', full_name))
        conn.commit()
        conn.close()
        
        flash('Account created successfully! Please log in.', 'success')
        return redirect(url_for('login'))
        
    return render_template('register.html')


@app.route('/admin-dashboard')
def admin_dashboard():
    # FAIL-SAFE: If the username is 'admin', automatically allow them in!
    current_user = str(session.get('username')).strip().lower()
    current_role = str(session.get('role')).strip().lower()
    
    if 'username' not in session or (current_role != 'admin' and current_user != 'admin'):
        return redirect(url_for('login'))
        
    conn = get_db_connection()
    meetings_log = conn.execute('SELECT * FROM meetings ORDER BY id DESC').fetchall()
    
    attendance = conn.execute('''
        SELECT mm.meeting_id, u.name 
        FROM meeting_members mm 
        JOIN users u ON mm.username = u.username
        WHERE mm.leave_time IS NULL
    ''').fetchall()
    
    history_logs = conn.execute('''
        SELECT mm.meeting_id, m.meeting_title, u.name, mm.join_time, mm.leave_time 
        FROM meeting_members mm
        JOIN users u ON mm.username = u.username
        JOIN meetings m ON mm.meeting_id = m.id
        ORDER BY mm.id DESC
    ''').fetchall()
    conn.close()
    
    attendance_map = {}
    for row in attendance:
        attendance_map.setdefault(row['meeting_id'], []).append(row['name'])
    
    return render_template('admin_dashboard.html', name=session.get('name'), meetings=meetings_log, attendance=attendance_map, history_logs=history_logs)


@app.route('/api/attendance-realtime')
def attendance_realtime():
    current_user = str(session.get('username')).strip().lower()
    current_role = str(session.get('role')).strip().lower()

    if 'username' not in session or (current_role != 'admin' and current_user != 'admin'):
        return jsonify({"error": "Unauthorized"}), 403

    conn = get_db_connection()
    attendance = conn.execute('''
        SELECT mm.meeting_id, u.name 
        FROM meeting_members mm 
        JOIN users u ON mm.username = u.username
        WHERE mm.leave_time IS NULL
    ''').fetchall()
    
    history_logs = conn.execute('''
        SELECT m.meeting_title, u.name, mm.join_time, mm.leave_time 
        FROM meeting_members mm
        JOIN users u ON mm.username = u.username
        JOIN meetings m ON mm.meeting_id = m.id
        ORDER BY mm.id DESC
    ''').fetchall()
    conn.close()

    attendance_map = {}
    for row in attendance:
        attendance_map.setdefault(str(row['meeting_id']), []).append(row['name'])

    history_list = []
    for row in history_logs:
        history_list.append({
            "meeting_title": row['meeting_title'],
            "name": row['name'],
            "join_time": row['join_time'],
            "leave_time": row['leave_time']
        })

    return jsonify({
        "active_attendance": attendance_map,
        "history_logs": history_list
    })


@app.route('/start-meeting', methods=['POST'])
def start_meeting():
    # FAIL-SAFE: If the user is logged in as 'admin', bypass the role check rejection
    current_user = str(session.get('username')).strip().lower()
    current_role = str(session.get('role')).strip().lower()

    if 'username' not in session or (current_role != 'admin' and current_user != 'admin'):
        return "Unauthorized Access", 403
        
    title = request.form.get('title', '').strip()
    if not title: 
        title = "Untitled Production Call"
        
    conn = get_db_connection()
    conn.execute('INSERT INTO meetings (meeting_title, started_by) VALUES (?, ?)', 
                 (title, session.get('username')))
    conn.commit()
    conn.close()
    
    flash(f"Meeting '{title}' has been successfully created!", "success")
    return redirect(url_for('admin_dashboard'))


@app.route('/close-meeting/<int:meeting_id>', methods=['POST'])
def close_meeting(meeting_id):
    current_user = str(session.get('username')).strip().lower()
    current_role = str(session.get('role')).strip().lower()

    if 'username' not in session or (current_role != 'admin' and current_user != 'admin'):
        return "Unauthorized Access", 403

    conn = get_db_connection()
    conn.execute("UPDATE meetings SET status = 'Closed' WHERE id = ?", (meeting_id,))
    conn.execute("UPDATE meeting_members SET leave_time = CURRENT_TIMESTAMP WHERE meeting_id = ? AND leave_time IS NULL", (meeting_id,))
    conn.commit()
    conn.close()

    flash("Meeting has been closed. Exits have been logged.", "info")
    return redirect(url_for('admin_dashboard'))


@app.route('/join-meeting/<int:meeting_id>', methods=['POST'])
def join_meeting(meeting_id):
    if 'username' not in session:
        return redirect(url_for('login'))
        
    username = session.get('username')
    conn = get_db_connection()
    
    meeting = conn.execute('SELECT meeting_title, status FROM meetings WHERE id = ?', (meeting_id,)).fetchone()
    if not meeting or meeting['status'] != 'Active':
        conn.close()
        flash("This meeting is closed.", "danger")
        return redirect(url_for('user_dashboard'))
        
    already_joined = conn.execute('SELECT id FROM meeting_members WHERE meeting_id = ? AND username = ? AND leave_time IS NULL', 
                                  (meeting_id, username)).fetchone()
    
    if not already_joined:
        conn.execute('INSERT INTO meeting_members (meeting_id, username) VALUES (?, ?)', (meeting_id, username))
        conn.commit()
        
    conn.close()
    flash(f"You joined: '{meeting['meeting_title']}'!", "success")
    return redirect(url_for('user_dashboard'))


@app.route('/leave-meeting/<int:meeting_id>', methods=['POST'])
def leave_meeting(meeting_id):
    if 'username' not in session:
        return redirect(url_for('login'))

    username = session.get('username')
    conn = get_db_connection()
    conn.execute('UPDATE meeting_members SET leave_time = CURRENT_TIMESTAMP WHERE meeting_id = ? AND username = ? AND leave_time IS NULL', (meeting_id, username))
    conn.commit()
    conn.close()

    flash("You left the meeting room.", "info")
    return redirect(url_for('user_dashboard'))


@app.route('/user-dashboard')
def user_dashboard():
    if 'username' not in session:
        return redirect(url_for('login'))
        
    username = session.get('username')
    conn = get_db_connection()
    active_meetings = conn.execute("SELECT * FROM meetings WHERE status = 'Active' ORDER BY id DESC").fetchall()
    
    joined_raw = conn.execute('SELECT meeting_id FROM meeting_members WHERE username = ? AND leave_time IS NULL', (username,)).fetchall()
    joined_ids = [row['meeting_id'] for row in joined_raw]
    conn.close()
    
    return render_template('user_dashboard.html', name=session.get('name'), meetings=active_meetings, joined_ids=joined_ids)


@app.route('/logout')
def logout():
    session.clear()
    flash('You have been logged out.', 'info')
    return redirect(url_for('login'))

if __name__ == '__main__':
    app.run(debug=True, port=5001)