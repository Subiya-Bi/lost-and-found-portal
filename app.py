from flask import Flask, render_template, request, redirect, session, url_for
from flask_mysqldb import MySQL
from werkzeug.utils import secure_filename
import os
from config import *
from fuzzywuzzy import fuzz
# Ensure upload folder exists
if not os.path.exists(UPLOAD_FOLDER):
    os.makedirs(UPLOAD_FOLDER)

app = Flask(__name__)
app.config.from_object('config')

mysql = MySQL(app)

# ---------------- LOGIN ----------------
@app.route('/', methods=['GET', 'POST'])
def login():
    error = None

    if request.method == 'POST':
        email = request.form['email']
        password = request.form['password']

        cur = mysql.connection.cursor()
        cur.execute(
            "SELECT user_id, name, email, password, role FROM users WHERE email=%s AND password=%s",
            (email, password)
        )
        user = cur.fetchone()
        cur.close()

        if user:
            session['user_id'] = user[0]
            session['role'] = user[4]

            if session['role'] == 'admin':
                return redirect('/admin/dashboard')
            else:
                return redirect('/dashboard')
        else:
            error = "Invalid email or password"

    return render_template('login.html', error=error)
import cv2
import os
from skimage.metrics import structural_similarity as ssim

def compare_images(img1_path, img2_path):
    try:
        img1 = cv2.imread(img1_path)
        img2 = cv2.imread(img2_path)

        img1 = cv2.resize(img1, (300, 300))
        img2 = cv2.resize(img2, (300, 300))

        gray1 = cv2.cvtColor(img1, cv2.COLOR_BGR2GRAY)
        gray2 = cv2.cvtColor(img2, cv2.COLOR_BGR2GRAY)

        # 🔥 blur improves matching
        gray1 = cv2.GaussianBlur(gray1, (5,5), 0)
        gray2 = cv2.GaussianBlur(gray2, (5,5), 0)

        score, _ = ssim(gray1, gray2, full=True)

        return int(score * 100)

    except:
        return 0
def generate_matches():
    cur = mysql.connection.cursor()

    cur.execute("""
SELECT * FROM lost_items 
WHERE item_id NOT IN (
    SELECT lost_item_id FROM matches 
    WHERE status IN ('Completed', 'Closed')
)
""")
    lost = cur.fetchall()

    cur.execute("""
SELECT * FROM found_items 
WHERE item_id NOT IN (
    SELECT found_item_id FROM matches 
    WHERE status IN ('Completed', 'Closed')
)
""")
    found = cur.fetchall()

    for l in lost:

        best_match = None
        best_score = 0

        for f in found:

            # ❌ skip same user
            if l[1] == f[1]:
                continue

            # 🔹 TEXT DATA
            lost_name = str(l[2]).strip().lower()
            lost_cat  = str(l[3]).strip().lower()
            lost_desc = str(l[4]).strip().lower()
            lost_loc  = str(l[5]).strip().lower()

            found_name = str(f[2]).strip().lower()
            found_cat  = str(f[3]).strip().lower()
            found_desc = str(f[4]).strip().lower()
            found_loc  = str(f[5]).strip().lower()

            # 📸 IMAGE SCORE
            lost_img = l[7]
            found_img = f[7]

            lost_path = os.path.join(UPLOAD_FOLDER, lost_img)
            found_path = os.path.join(UPLOAD_FOLDER, found_img)

            if os.path.exists(lost_path) and os.path.exists(found_path):
                image_score = compare_images(lost_path, found_path)
            else:
                image_score = 0

            # 🔍 TEXT SCORES
            name_score = fuzz.token_sort_ratio(lost_name, found_name)
            cat_score  = fuzz.ratio(lost_cat, found_cat)
            desc_score = fuzz.token_set_ratio(lost_desc, found_desc)
            loc_score  = fuzz.ratio(lost_loc, found_loc)

            # 🧠 BALANCED FINAL SCORE
            similarity = int(
                (name_score * 0.3) +
                (cat_score * 0.2) +
                (desc_score * 0.2) +
                (loc_score * 0.1) +
                (image_score * 0.2)
            )

            # 🎯 BEST MATCH
            if similarity > best_score:
                best_score = similarity
                best_match = f

        # ✅ SAVE MATCH
        if best_match and best_score >= 65:

            cur.execute("""
                SELECT * FROM matches 
                WHERE lost_item_id=%s AND found_item_id=%s
            """, (l[0], best_match[0]))

            if not cur.fetchone():
                cur.execute("""
                    INSERT INTO matches 
                    (user_id, lost_item_id, found_item_id, similarity_ratio, status)
                    VALUES (%s, %s, %s, %s, %s)
                """, (l[1], l[0], best_match[0], best_score, 'Pending'))

    mysql.connection.commit()
    cur.close()
# ---------------- REGISTER ----------------
@app.route('/register', methods=['GET','POST'])
def register():
    if request.method == 'POST':
        data = request.form
        cur = mysql.connection.cursor()
        cur.execute("INSERT INTO users (name,email,password,role) VALUES (%s,%s,%s,%s)",
                    (data['name'], data['email'], data['password'], 'user'))
        mysql.connection.commit()
        cur.close()
        return redirect('/')
    return render_template('register.html')

# ---------------- USER DASHBOARD ----------------
@app.route('/dashboard')
def dashboard():
    return render_template('dashboard_user.html')

# ---------------- REPORT LOST ----------------
@app.route('/lost', methods=['GET','POST'])
def lost():
    if request.method == 'POST':
        file = request.files['image']
        filename = secure_filename(file.filename)
        file.save(os.path.join(UPLOAD_FOLDER, filename))

        data = request.form
        cur = mysql.connection.cursor()
        cur.execute("""INSERT INTO lost_items 
        (user_id,item_name,category,description,location,date_lost,image)
        VALUES (%s,%s,%s,%s,%s,%s,%s)""",
        (session['user_id'], data['item'], data['cat'], data['desc'],
         data['loc'], data['date'], filename))
        mysql.connection.commit()
        cur.close()
        return redirect('/dashboard')

    return render_template('report_lost.html')

# ---------------- REPORT FOUND ----------------
@app.route('/found', methods=['GET','POST'])
def found():
    if request.method == 'POST':
        file = request.files['image']
        filename = secure_filename(file.filename)
        file.save(os.path.join(UPLOAD_FOLDER, filename))

        data = request.form
        cur = mysql.connection.cursor()
        cur.execute("""INSERT INTO found_items 
        (user_id,item_name,category,description,location,date_found,image)
        VALUES (%s,%s,%s,%s,%s,%s,%s)""",
        (session['user_id'], data['item'], data['cat'], data['desc'],
         data['loc'], data['date'], filename))
        mysql.connection.commit()
        cur.close()
        return redirect('/dashboard')

    return render_template('report_found.html')

@app.route('/admin/lost')
def admin_lost():
    cur = mysql.connection.cursor()
    cur.execute("SELECT * FROM lost_items")
    data = cur.fetchall()
    cur.close()
    return render_template('admin_lost.html', data=data)


@app.route('/admin/found')
def admin_found():
    cur = mysql.connection.cursor()
    cur.execute("SELECT * FROM found_items")
    data = cur.fetchall()
    cur.close()
    return render_template('admin_found.html', data=data)


@app.route('/admin/matches')
def admin_matches():
    cur = mysql.connection.cursor()

    cur.execute("""
SELECT 
    m.id,
    u1.name,
    u2.name,
    li.item_name,
    li.image,
    fi.item_name,
    fi.image,
    m.similarity_ratio,
    m.status
FROM matches m
LEFT JOIN lost_items li ON m.lost_item_id = li.item_id
LEFT JOIN found_items fi ON m.found_item_id = fi.item_id
LEFT JOIN users u1 ON li.user_id = u1.user_id
LEFT JOIN users u2 ON fi.user_id = u2.user_id
""")

    data = cur.fetchall()
    cur.close()

    return render_template('admin_matches.html', matches=data)
# ---------------- ADMIN DASHBOARD ----------------
@app.route('/admin/dashboard')
def admin_dashboard():

    # 🔒 SECURITY CHECK (MUST BE FIRST)
    if session.get('role') != 'admin':
        return redirect('/')

    generate_matches()
    cur = mysql.connection.cursor()

    # Matches table
    cur.execute("""
    SELECT 
        m.id,

        u1.name AS lost_user,
        u2.name AS found_user,

        li.item_name AS lost_item,
        li.image AS lost_image,

        fi.item_name AS found_item,
        fi.image AS found_image,

        m.similarity_ratio,
        m.status

    FROM matches m

    LEFT JOIN lost_items li ON m.lost_item_id = li.item_id
    LEFT JOIN found_items fi ON m.found_item_id = fi.item_id

    LEFT JOIN users u1 ON li.user_id = u1.user_id
    LEFT JOIN users u2 ON fi.user_id = u2.user_id

    ORDER BY m.id DESC
    """)
    matches = cur.fetchall()

    # Stats
    cur.execute("SELECT COUNT(*) FROM lost_items")
    total_lost = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM found_items")
    total_found = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM matches")
    total_matches = cur.fetchone()[0]

    cur.close()

    return render_template(
        'dashboard_admin.html',
        matches=matches,
        total_lost=total_lost,
        total_found=total_found,
        total_matches=total_matches
    )
@app.route('/matches')
def matches():

    if 'user_id' not in session:
        return redirect('/')

    cur = mysql.connection.cursor()

    cur.execute("""
        SELECT 
            m.id,   -- 👈 ADD THIS
            li.item_name,
            fi.item_name,
            li.location,
            fi.location,
            li.image,
            fi.image,
            m.similarity_ratio,
            m.status
        FROM matches m
        JOIN lost_items li ON m.lost_item_id = li.item_id
        JOIN found_items fi ON m.found_item_id = fi.item_id
        WHERE li.user_id = %s
    """, (session['user_id'],))

    data = cur.fetchall()
    cur.close()

    return render_template('matches.html', data=data)
@app.route('/claim/<int:match_id>')
def claim_item(match_id):

    if 'user_id' not in session:
        return redirect('/')

    cur = mysql.connection.cursor()

    # ✅ 1. Get item name
    cur.execute("""
        SELECT li.item_name 
        FROM matches m
        JOIN lost_items li ON m.lost_item_id = li.item_id
        WHERE m.id=%s
    """, (match_id,))
    
    item = cur.fetchone()
    item_name = item[0] if item else "your item"

    # ✅ 2. Get lost_item_id
    cur.execute("""
        SELECT lost_item_id 
        FROM matches 
        WHERE id=%s
    """, (match_id,))
    
    lost_item_id = cur.fetchone()[0]

    # ✅ 3. Mark as Completed
    cur.execute("""
        UPDATE matches 
        SET status='Completed'
        WHERE id=%s
    """, (match_id,))

    # ✅ 4. Close other matches (IMPORTANT)
    cur.execute("""
        UPDATE matches 
        SET status='Closed'
        WHERE lost_item_id=%s AND id != %s
    """, (lost_item_id, match_id))

    # ✅ 5. Notify claimer
    cur.execute("""
        INSERT INTO notifications(user_id, message)
        VALUES (%s, %s)
    """, (session['user_id'], f"You claimed '{item_name}' successfully"))

    # ✅ 6. Notify finder
    cur.execute("""
        SELECT fi.user_id
        FROM matches m
        JOIN found_items fi ON m.found_item_id = fi.item_id
        WHERE m.id=%s
    """, (match_id,))
    
    finder = cur.fetchone()

    if finder:
        cur.execute("""
            INSERT INTO notifications(user_id, message)
            VALUES (%s, %s)
        """, (finder[0], f"Your item '{item_name}' was claimed"))

    mysql.connection.commit()

    # ✅ 7. Get details for display page
    cur.execute("""
        SELECT 
            u1.name, u1.email,
            u2.name, u2.email,
            li.item_name
        FROM matches m
        JOIN lost_items li ON m.lost_item_id = li.item_id
        JOIN found_items fi ON m.found_item_id = fi.item_id
        JOIN users u1 ON li.user_id = u1.user_id
        JOIN users u2 ON fi.user_id = u2.user_id
        WHERE m.id=%s
    """, (match_id,))

    details = cur.fetchone()

    cur.close()

    return render_template('claim_details.html', data=details)
@app.route('/history')
def history():
    cur = mysql.connection.cursor()

    # Get user's lost + found items
    cur.execute("""
    SELECT 'Lost' AS type, item_name, location, image FROM lost_items 
    WHERE user_id = %s
    UNION
    SELECT 'Found' AS type, item_name, location, image FROM found_items 
    WHERE user_id = %s
    """, (session['user_id'], session['user_id']))

    data = cur.fetchall()
    cur.close()

    return render_template('history.html', data=data)
@app.route('/logout')
def logout():
    session.clear()
    return redirect('/')

# ---------------- APPROVE / REJECT ----------------
@app.route('/admin/approve/<int:match_id>')
def approve_match(match_id):
    cur = mysql.connection.cursor()

    # ✅ Get item name
    cur.execute("""
        SELECT li.item_name
        FROM matches m
        JOIN lost_items li ON m.lost_item_id = li.item_id
        WHERE m.id=%s
    """, (match_id,))
    
    item = cur.fetchone()
    item_name = item[0] if item else "your item"

    # ✅ Update status
    cur.execute("UPDATE matches SET status='Approved' WHERE id=%s", (match_id,))

    # ✅ Get user_id
    cur.execute("SELECT user_id FROM matches WHERE id=%s", (match_id,))
    user_id = cur.fetchone()[0]

    # ✅ Send detailed notification
    cur.execute("""
        INSERT INTO notifications(user_id, message)
        VALUES (%s, %s)
    """, (user_id, f"Your item '{item_name}' was approved"))

    mysql.connection.commit()
    cur.close()

    return redirect('/admin/dashboard')

@app.route('/notifications')
def notifications():
    if 'user_id' not in session:
        return redirect('/')

    cur = mysql.connection.cursor()

    cur.execute("""
        SELECT * FROM notifications
        WHERE user_id=%s
        ORDER BY id DESC
    """, (session['user_id'],))

    data = cur.fetchall()

    # Mark as read
    cur.execute("""
        UPDATE notifications SET is_read=1
        WHERE user_id=%s
    """, (session['user_id'],))

    mysql.connection.commit()
    cur.close()

    return render_template('notifications.html', notifications=data)
@app.route('/view_contact/<int:match_id>')
def view_contact(match_id):

    if 'user_id' not in session:
        return redirect('/')

    cur = mysql.connection.cursor()

    cur.execute("""
        SELECT 
            u1.name, u1.email,
            u2.name, u2.email,
            li.item_name
        FROM matches m
        JOIN lost_items li ON m.lost_item_id = li.item_id
        JOIN found_items fi ON m.found_item_id = fi.item_id
        JOIN users u1 ON li.user_id = u1.user_id
        JOIN users u2 ON fi.user_id = u2.user_id
        WHERE m.id=%s
    """, (match_id,))

    details = cur.fetchone()
    cur.close()

    return render_template('claim_details.html', data=details)

@app.route('/admin/reject/<int:match_id>')
@app.route('/admin/reject/<int:match_id>')
def reject_match(match_id):
    cur = mysql.connection.cursor()

    # ✅ Get item name
    cur.execute("""
        SELECT li.item_name
        FROM matches m
        JOIN lost_items li ON m.lost_item_id = li.item_id
        WHERE m.id=%s
    """, (match_id,))
    
    item = cur.fetchone()
    item_name = item[0] if item else "your item"

    # ✅ Update status
    cur.execute("UPDATE matches SET status='Rejected' WHERE id=%s", (match_id,))

    # ✅ Get user_id
    cur.execute("SELECT user_id FROM matches WHERE id=%s", (match_id,))
    user_id = cur.fetchone()[0]

    # ✅ Send detailed notification
    cur.execute("""
        INSERT INTO notifications(user_id, message)
        VALUES (%s, %s)
    """, (user_id, f"Your item '{item_name}' was rejected"))

    mysql.connection.commit()
    cur.close()

    return redirect('/admin/dashboard')

# ---------------- RUN APP ----------------
if __name__ == '__main__':
    app.secret_key = app.config['SECRET_KEY']
    app.run(debug=True, host='127.0.0.1', port=5001)
