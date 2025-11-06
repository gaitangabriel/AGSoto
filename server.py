# -*- coding: utf-8 -*-
# server_final_chat.py — Mini Facebook local con Flask + SQLite + Base64 + Chat en tiempo real

from flask import Flask, request, redirect, session, render_template_string, jsonify
from flask_socketio import SocketIO, emit, join_room
import sqlite3, base64, datetime

app = Flask(__name__)
app.secret_key = "clave_super_segura"
socketio = SocketIO(app)

# ------------------ BASE DE DATOS ------------------
def init_db():
    conn = sqlite3.connect("red.db")
    c = conn.cursor()
    # Usuarios
    c.execute("""CREATE TABLE IF NOT EXISTS usuarios (
        id TEXT PRIMARY KEY,
        nombre TEXT,
        clave TEXT,
        foto TEXT
    )""")
    # Publicaciones
    c.execute("""CREATE TABLE IF NOT EXISTS publicaciones (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        usuario_id TEXT,
        texto TEXT,
        imagen TEXT,
        fecha TEXT
    )""")
    # Likes
    c.execute("""CREATE TABLE IF NOT EXISTS likes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        usuario_id TEXT,
        publicacion_id INTEGER
    )""")
    # Comentarios
    c.execute("""CREATE TABLE IF NOT EXISTS comentarios (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        usuario_id TEXT,
        publicacion_id INTEGER,
        texto TEXT,
        fecha TEXT
    )""")
    # Notificaciones
    c.execute("""CREATE TABLE IF NOT EXISTS notificaciones (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        usuario_id TEXT,
        mensaje TEXT,
        leido INTEGER DEFAULT 0,
        fecha TEXT
    )""")
    # Amigos
    c.execute("""CREATE TABLE IF NOT EXISTS amigos (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        usuario1 TEXT,
        usuario2 TEXT
    )""")
    # Solicitudes de amistad
    c.execute("""CREATE TABLE IF NOT EXISTS solicitudes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        de_id TEXT,
        para_id TEXT
    )""")
    # Mensajes chat
    c.execute("""CREATE TABLE IF NOT EXISTS mensajes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        de_id TEXT,
        para_id TEXT,
        mensaje TEXT,
        fecha TEXT
    )""")
    conn.commit()
    conn.close()

init_db()

# ------------------ FUNCIONES ------------------
def query(sql, params=(), one=False):
    conn = sqlite3.connect("red.db")
    c = conn.cursor()
    c.execute(sql, params)
    data = c.fetchall()
    conn.commit()
    conn.close()
    return (data[0] if data else None) if one else data

def user_actual():
    if "user_id" in session:
        u = query("SELECT id,nombre,clave,foto FROM usuarios WHERE id=?", (session["user_id"],), one=True)
        return u
    return None

def convertir_img(file):
    if not file: return None
    data = file.read()
    return base64.b64encode(data).decode("utf-8")

def amigos_de(uid):
    rows = query("SELECT usuario1,usuario2 FROM amigos WHERE usuario1=? OR usuario2=?", (uid, uid))
    amigos = set()
    for u1,u2 in rows:
        amigos.add(u1 if u2==uid else u2)
    return amigos

def room_id(u1,u2):
    return "_".join(sorted([u1,u2]))

# ------------------ RUTAS ------------------

@app.route("/")
def login():
    return render_template_string(login_html)

@app.route("/login", methods=["POST"])
def do_login():
    dni = request.form["dni"]
    clave = request.form["clave"]
    u = query("SELECT id,clave FROM usuarios WHERE id=?", (dni,), one=True)
    if u and u[1] == clave:
        session["user_id"] = dni
        return redirect("/feed")
    return render_template_string(login_html, error="DNI o clave incorrectos")

@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")

@app.route("/registro", methods=["GET","POST"])
def registro():
    if request.method == "POST":
        dni = request.form["dni"]
        nombre = request.form["nombre"]
        clave = request.form["clave"]
        foto = request.files["foto"]
        if not (dni and nombre and clave):
            return render_template_string(registro_html, error="Complete todos los campos")
        if query("SELECT id FROM usuarios WHERE id=?", (dni,), one=True):
            return render_template_string(registro_html, error="DNI ya registrado")
        foto_b64 = convertir_img(foto)
        query("INSERT INTO usuarios (id,nombre,clave,foto) VALUES (?,?,?,?)", (dni,nombre,clave,foto_b64))
        session["user_id"] = dni
        return redirect("/feed")
    return render_template_string(registro_html)

# ------------------ FEED ------------------

def cargar_feed():
    posts = query("""SELECT p.id, u.nombre, u.foto, p.texto, p.imagen, p.fecha, u.id 
                     FROM publicaciones p JOIN usuarios u ON p.usuario_id=u.id 
                     ORDER BY p.id DESC""")
    data=[]
    for p in posts:
        likes = query("SELECT COUNT(*) FROM likes WHERE publicacion_id=?", (p[0],), one=True)[0]
        comentarios = query("""SELECT c.texto, u.nombre, u.foto, u.id, c.id
                               FROM comentarios c 
                               JOIN usuarios u ON c.usuario_id=u.id 
                               WHERE c.publicacion_id=?""", (p[0],))
        data.append({
            "id":p[0],
            "nombre":p[1],
            "foto":p[2],
            "texto":p[3],
            "imagen":p[4],
            "fecha":p[5],
            "usuario_id":p[6],
            "likes":likes,
            "comentarios": comentarios
        })
    return data

@app.route("/feed", methods=["GET","POST"])
def feed():
    user = user_actual()
    if not user: return redirect("/")
    if request.method == "POST":
        texto = request.form.get("texto","").strip()
        img = request.files.get("imagen")
        if texto == "" and (not img or img.filename == ""):
            return render_template_string(feed_html, user=user, posts=cargar_feed(), error="No se puede publicar vacío")
        img_b64 = convertir_img(img)
        fecha = datetime.datetime.now().strftime("%d/%m/%Y %H:%M")
        query("INSERT INTO publicaciones (usuario_id,texto,imagen,fecha) VALUES (?,?,?,?)", (user[0], texto, img_b64, fecha))
        return redirect("/feed")
    return render_template_string(feed_html, user=user, posts=cargar_feed(), solicitudes=query("SELECT * FROM solicitudes WHERE para_id=?", (user[0],)))

# ------------------ AMIGOS ------------------

@app.route("/solicitar/<uid>")
def solicitar(uid):
    user = user_actual()
    if not user: return redirect("/")
    if uid == user[0]: return redirect("/feed")
    existe = query("SELECT id FROM solicitudes WHERE de_id=? AND para_id=?", (user[0], uid), one=True)
    if not existe:
        query("INSERT INTO solicitudes (de_id, para_id) VALUES (?,?)", (user[0], uid))
    return redirect("/feed")

@app.route("/aceptar/<int:sid>")
def aceptar(sid):
    user = user_actual()
    if not user: return redirect("/")
    s = query("SELECT de_id,para_id FROM solicitudes WHERE id=?", (sid,), one=True)
    if s and s[1] == user[0]:
        query("INSERT INTO amigos (usuario1,usuario2) VALUES (?,?)", (s[0],s[1]))
        query("DELETE FROM solicitudes WHERE id=?", (sid,))
    return redirect("/feed")

@app.route("/rechazar/<int:sid>")
def rechazar(sid):
    user = user_actual()
    if not user: return redirect("/")
    query("DELETE FROM solicitudes WHERE id=?", (sid,))
    return redirect("/feed")

# ------------------ LIKES ------------------
@app.route("/like/<int:pid>")
def like(pid):
    user = user_actual()
    if not user: return jsonify({"error":"No autorizado"}), 401
    existe = query("SELECT id FROM likes WHERE usuario_id=? AND publicacion_id=?", (user[0], pid), one=True)
    if not existe:
        query("INSERT INTO likes (usuario_id,publicacion_id) VALUES (?,?)", (user[0],pid))
        pub = query("SELECT usuario_id,texto FROM publicaciones WHERE id=?", (pid,), one=True)
        if pub and pub[0] != user[0]:
            mensaje = f"{user[1]} le dio me gusta a tu publicación: {pub[1][:20]}..."
            query("INSERT INTO notificaciones (usuario_id,mensaje,leido,fecha) VALUES (?,?,0,?)",
                  (pub[0], mensaje, datetime.datetime.now().strftime("%d/%m/%Y %H:%M")))
    likes = query("SELECT COUNT(*) FROM likes WHERE publicacion_id=?", (pid,), one=True)[0]
    return jsonify({"likes": likes})

# ------------------ COMENTARIOS ------------------
@app.route("/comentar/<int:pid>", methods=["POST"])
def comentar(pid):
    user = user_actual()
    if not user: return redirect("/")
    texto = request.form.get("texto","").strip()
    if texto == "": return redirect("/feed")
    fecha = datetime.datetime.now().strftime("%d/%m/%Y %H:%M")
    query("INSERT INTO comentarios (usuario_id,publicacion_id,texto,fecha) VALUES (?,?,?,?)",
          (user[0],pid,texto,fecha))
    pub = query("SELECT usuario_id,texto FROM publicaciones WHERE id=?", (pid,), one=True)
    if pub and pub[0] != user[0]:
        mensaje = f"{user[1]} comentó tu publicación: {texto[:20]}..."
        query("INSERT INTO notificaciones (usuario_id,mensaje,leido,fecha) VALUES (?,?,0,?)",
              (pub[0], mensaje, fecha))
    return redirect("/feed")

@app.route("/eliminar_comentario/<int:cid>")
def eliminar_comentario(cid):
    user = user_actual()
    if not user: return redirect("/")
    comentario = query("SELECT usuario_id FROM comentarios WHERE id=?", (cid,), one=True)
    if comentario and comentario[0] == user[0]:
        query("DELETE FROM comentarios WHERE id=?", (cid,))
    return redirect("/feed")

# ------------------ PERFIL ------------------
@app.route("/perfil", methods=["GET","POST"])
def perfil():
    user = user_actual()
    if not user: return redirect("/")
    
    if request.method == "POST":
        nuevo_nombre = request.form.get("nombre","").strip()
        nueva_clave = request.form.get("clave","").strip()
        nueva_foto = request.files.get("foto")
        updates = []
        params = []

        if nuevo_nombre and nuevo_nombre != user[1]:
            updates.append("nombre=?")
            params.append(nuevo_nombre)
        if nueva_clave and nueva_clave != user[2]:
            updates.append("clave=?")
            params.append(nueva_clave)
        if nueva_foto and nueva_foto.filename != "":
            foto_b64 = convertir_img(nueva_foto)
            updates.append("foto=?")
            params.append(foto_b64)

        if updates:
            params.append(user[0])
            query(f"UPDATE usuarios SET {','.join(updates)} WHERE id=?", params)
            user = query("SELECT id,nombre,clave,foto FROM usuarios WHERE id=?", (user[0],), one=True)
    
    posts = query("""SELECT id,texto,imagen,fecha FROM publicaciones 
                     WHERE usuario_id=? ORDER BY id DESC""", (user[0],))
    notis = query("SELECT mensaje,fecha FROM notificaciones WHERE usuario_id=? ORDER BY id DESC", (user[0],))
    return render_template_string(perfil_html, user=user, posts=posts, notis=notis, solicitudes=query("SELECT * FROM solicitudes WHERE para_id=?", (user[0],)))

@app.route("/perfil/<uid>")
def perfil_otro(uid):
    user = user_actual()
    if not user: return redirect("/")
    otro = query("SELECT id,nombre,clave,foto FROM usuarios WHERE id=?", (uid,), one=True)
    if not otro: return redirect("/feed")
    posts = query("""SELECT id,texto,imagen,fecha FROM publicaciones 
                     WHERE usuario_id=? ORDER BY id DESC""", (uid,))
    return render_template_string(perfil_html_otro, user=otro, posts=posts)

@app.route("/eliminar/<int:pid>")
def eliminar(pid):
    user = user_actual()
    if not user: return redirect("/")
    query("DELETE FROM publicaciones WHERE id=? AND usuario_id=?", (pid,user[0]))
    query("DELETE FROM likes WHERE publicacion_id=?", (pid,))
    query("DELETE FROM comentarios WHERE publicacion_id=?", (pid,))
    return redirect("/perfil")
    
@app.route("/buscar_usuarios")
def buscar_usuarios():
    user = user_actual()
    if not user: return jsonify([])
    q = request.args.get("q","").strip()
    if not q: return jsonify([])
    users = query("SELECT id,nombre FROM usuarios WHERE nombre LIKE ? AND id!=?", (f"%{q}%", user[0]))
    return jsonify([{"id":u[0], "nombre":u[1]} for u in users])

# ------------------ SOCKET.IO CHAT ------------------

@socketio.on("join")
def on_join(data):
    user = user_actual()
    friend_id = data.get("friend_id")
    if user and friend_id in amigos_de(user[0]):
        join_room(room_id(user[0], friend_id))

@socketio.on("send_message")
def handle_send_message(data):
    user = user_actual()
    friend_id = data.get("friend_id")
    mensaje = data.get("mensaje","").strip()
    if user and friend_id in amigos_de(user[0]) and mensaje:
        fecha = datetime.datetime.now().strftime("%d/%m/%Y %H:%M")
        query("INSERT INTO mensajes (de_id,para_id,mensaje,fecha) VALUES (?,?,?,?)", (user[0], friend_id, mensaje, fecha))
        emit("receive_message", {"de_id":user[0], "para_id":friend_id, "mensaje":mensaje, "fecha":fecha}, room=room_id(user[0],friend_id))

# ------------------ HTML ------------------

base_css = """
<canvas id="particles"></canvas>
<style>
body{font-family:Arial;background:#e9ebee;margin:0; color:white;}
header{background:#1877f2;color:white;padding:10px;font-size:20px;}
#particles {
            position: fixed;
            top: 0;
            left: 0;
            width: 100%;
            height: 100%;
            z-index: -1;
            background: radial-gradient(circle at top, #02101f, #000000);
        }
.container{max-width:700px;margin:20px auto;padding:15px;border-radius:10px;box-shadow:0 0 5px #ccc;}
input,button,textarea{width:100%;padding:8px;margin:5px 0;border-radius:5px;border:1px solid #ccc;}
button{background:#1877f2;color:white;border:none;font-weight:bold;}
.post{border-bottom:1px solid #ccc;padding:10px;}
.post img{max-width:100%;border-radius:10px;margin-top:5px;}
.comentario{margin-left:40px;background:#f0f2f5;padding:5px;border-radius:5px;margin-top:3px;display:flex;align-items:center;}
.comentario b{margin-right:5px;}
.comentario img.foto{width:30px;height:30px;margin-right:5px;border-radius:50%;object-fit:cover;}
.foto{width:40px;height:40px;border-radius:50%;object-fit:cover;vertical-align:middle;margin-right:5px;}
.error{color:red;text-align:center;}
a{color:white;text-decoration:none;}
a:hover{color:red;text-decoration:none;}
</style>
<script>
        // ======== Fondo de partículas ADN ========
        const canvas = document.getElementById('particles');
        const ctx = canvas.getContext('2d');
        let particles = [];
        const numParticles = 100;
        const connectDist = 120;

        function resize() {
            canvas.width = window.innerWidth;
            canvas.height = window.innerHeight;
        }

        window.addEventListener('resize', resize);
        resize();

        for (let i = 0; i < numParticles; i++) {
            particles.push({
                x: Math.random() * canvas.width,
                y: Math.random() * canvas.height,
                vx: (Math.random() - 0.5) * 1,
                vy: (Math.random() - 0.5) * 1,
            });
        }

        function animate() {
            ctx.clearRect(0, 0, canvas.width, canvas.height);
            for (let i = 0; i < particles.length; i++) {
                let p = particles[i];
                p.x += p.vx;
                p.y += p.vy;

                if (p.x < 0 || p.x > canvas.width) p.vx *= -1;
                if (p.y < 0 || p.y > canvas.height) p.vy *= -1;

                ctx.beginPath();
                ctx.arc(p.x, p.y, 2, 0, Math.PI * 2);
                ctx.fillStyle = '#00bfff';
                ctx.fill();

                for (let j = i + 1; j < particles.length; j++) {
                    let p2 = particles[j];
                    let dx = p.x - p2.x;
                    let dy = p.y - p2.y;
                    let dist = Math.sqrt(dx * dx + dy * dy);
                    if (dist < connectDist) {
                        ctx.strokeStyle = 'rgba(0,191,255,' + (1 - dist / connectDist) + ')';
                        ctx.lineWidth = 1;
                        ctx.beginPath();
                        ctx.moveTo(p.x, p.y);
                        ctx.lineTo(p2.x, p2.y);
                        ctx.stroke();
                    }
                }
            }
            requestAnimationFrame(animate);
        }

        animate();
    </script>
"""

login_html = base_css + """
<!doctype html>
<html lang="es">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>AG-Login</title>
<style>
body {
    background: radial-gradient(circle at top, #02101f, #000000);
    color: #00bfff; font-family: 'Poppins', sans-serif;
    display: flex; flex-direction: column; justify-content: center; align-items: center;
    height: 100vh; margin: 0;
}
#particles {
            position: fixed;
            top: 0;
            left: 0;
            width: 100%;
            height: 100%;
            z-index: -1;
            background: radial-gradient(circle at top, #02101f, #000000);
        }
h2 {font-size:2em; letter-spacing:2px; text-shadow:0 0 10px #00bfff; margin-bottom:20px;}
form .container{
    background: black;
    border:1px solid #00bfff;
    box-shadow:0 0 20px #00bfff33;
    border-radius:15px;
    padding:40px 50px;
    width:300px;
    text-align:left;
}
label {font-size:1em; color:#7dd3fc;}
input {width:100%; padding:10px; margin-top:5px; margin-bottom:15px;
    background-color:#001020; border:1px solid #00bfff; border-radius:8px;
    color:#00bfff; outline:none; transition: all 0.3s ease;}
input:focus {box-shadow:0 0 10px #00bfff; background-color:#002040;}
button {width:100%; background:linear-gradient(90deg,#0077ff,#00bfff);
    color:white; border:none; padding:12px; font-size:1em; font-weight:600;
    border-radius:8px; cursor:pointer; transition: all 0.3s ease;}
button:hover {box-shadow:0 0 15px #00bfff; transform:scale(1.05);}
p {text-align:center; color:red; margin-top:10px;}
footer {position:absolute; bottom:10px; text-align:center; color:#0088ff; font-size:0.9em;}
.social {margin-top:8px;}
.social a {color:#00bfff; margin:0 8px; text-decoration:none; font-size:1.3em; transition:0.3s;}
.social a:hover {color:white; text-shadow:0 0 10px #00bfff;}
@media (max-width:400px) {form {width:85%; padding:25px;}}
</style>
</head>
<body>
<canvas id="particles"></canvas>
<h2>Iniciar Sesión</h2>
<div class='container'>
<form method='post' action='/login'>
<input type='text' name='dni' placeholder='DNI'>
<input type='password' name='clave' placeholder='Clave'>
<button type='submit'>Entrar</button>
</form>
<p>¿No tienes cuenta? <a href='/registro'>Registrarse</a></p>
{% if error %}<p>{{error}}</p>{% endif %}
<footer>
<div class="social">
<a href="#" title="Facebook">🌐</a>
<a href="#" title="Twitter">💬</a>
<a href="#" title="Instagram">📷</a>
</div>
<p>© 2025 AG Systems. Todos los derechos reservados.</p>
</footer>
<script>
        // ======== Fondo de partículas ADN ========
        const canvas = document.getElementById('particles');
        const ctx = canvas.getContext('2d');
        let particles = [];
        const numParticles = 100;
        const connectDist = 120;

        function resize() {
            canvas.width = window.innerWidth;
            canvas.height = window.innerHeight;
        }

        window.addEventListener('resize', resize);
        resize();

        for (let i = 0; i < numParticles; i++) {
            particles.push({
                x: Math.random() * canvas.width,
                y: Math.random() * canvas.height,
                vx: (Math.random() - 0.5) * 1,
                vy: (Math.random() - 0.5) * 1,
            });
        }

        function animate() {
            ctx.clearRect(0, 0, canvas.width, canvas.height);
            for (let i = 0; i < particles.length; i++) {
                let p = particles[i];
                p.x += p.vx;
                p.y += p.vy;

                if (p.x < 0 || p.x > canvas.width) p.vx *= -1;
                if (p.y < 0 || p.y > canvas.height) p.vy *= -1;

                ctx.beginPath();
                ctx.arc(p.x, p.y, 2, 0, Math.PI * 2);
                ctx.fillStyle = '#00bfff';
                ctx.fill();

                for (let j = i + 1; j < particles.length; j++) {
                    let p2 = particles[j];
                    let dx = p.x - p2.x;
                    let dy = p.y - p2.y;
                    let dist = Math.sqrt(dx * dx + dy * dy);
                    if (dist < connectDist) {
                        ctx.strokeStyle = 'rgba(0,191,255,' + (1 - dist / connectDist) + ')';
                        ctx.lineWidth = 1;
                        ctx.beginPath();
                        ctx.moveTo(p.x, p.y);
                        ctx.lineTo(p2.x, p2.y);
                        ctx.stroke();
                    }
                }
            }
            requestAnimationFrame(animate);
        }

        animate();
    </script>
</body>
</html>
"""
registro_html = base_css + """
<canvas id="particles"></canvas>
<h2>Registro de usuario</h2>
<style>
body {
    background: radial-gradient(circle at top, #02101f, #000000);
    color: #00bfff; font-family: 'Poppins', sans-serif;
    display: flex; flex-direction: column; justify-content: center; align-items: center;
    height: 100vh; margin: 0;
}
#particles {
            position: fixed;
            top: 0;
            left: 0;
            width: 100%;
            height: 100%;
            z-index: -1;
            background: radial-gradient(circle at top, #02101f, #000000);
        }
h2 {font-size:2em; letter-spacing:2px; text-shadow:0 0 10px #00bfff; margin-bottom:20px;}
form .container{
    background: black; border:1px solid #00bfff; box-shadow:0 0 20px #00bfff33;
    border-radius:15px; padding:40px 50px; width:300px; text-align:left;
}
label {font-size:1em; color:#7dd3fc;}
input {
    width:100%; padding:10px; margin-top:5px; margin-bottom:15px;
    background-color:#001020; border:1px solid #00bfff; border-radius:8px;
    color:#00bfff; outline:none; transition: all 0.3s ease;
}
input:focus {box-shadow:0 0 10px #00bfff; background-color:#002040;}
button {
    width:100%; background:linear-gradient(90deg,#0077ff,#00bfff);
    color:white; border:none; padding:12px; font-size:1em; font-weight:600;
    border-radius:8px; cursor:pointer; transition: all 0.3s ease;
}
button:hover {box-shadow:0 0 15px #00bfff; transform:scale(1.05);}
p {text-align:center; color:red; margin-top:10px;}
footer {position:absolute; bottom:10px; text-align:center; color:#0088ff; font-size:0.9em;}
</style>

<div class='container'>
<form method='post' enctype='multipart/form-data'>
<input type='text' name='dni' placeholder='DNI'>
<input type='text' name='nombre' placeholder='Nombre'>
<input type='password' name='clave' placeholder='Clave'>
<label>Foto de perfil:</label>
<input type='file' name='foto' accept='image/*'>
<button type='submit'>Registrarse</button>
</form>
<p><a href='/'>Volver</a></p>
{% if error %}<div class='error'>{{error}}</div>{% endif %}
</div>
<script>
        // ======== Fondo de partículas ADN ========
        const canvas = document.getElementById('particles');
        const ctx = canvas.getContext('2d');
        let particles = [];
        const numParticles = 100;
        const connectDist = 120;

        function resize() {
            canvas.width = window.innerWidth;
            canvas.height = window.innerHeight;
        }

        window.addEventListener('resize', resize);
        resize();

        for (let i = 0; i < numParticles; i++) {
            particles.push({
                x: Math.random() * canvas.width,
                y: Math.random() * canvas.height,
                vx: (Math.random() - 0.5) * 1,
                vy: (Math.random() - 0.5) * 1,
            });
        }

        function animate() {
            ctx.clearRect(0, 0, canvas.width, canvas.height);
            for (let i = 0; i < particles.length; i++) {
                let p = particles[i];
                p.x += p.vx;
                p.y += p.vy;

                if (p.x < 0 || p.x > canvas.width) p.vx *= -1;
                if (p.y < 0 || p.y > canvas.height) p.vy *= -1;

                ctx.beginPath();
                ctx.arc(p.x, p.y, 2, 0, Math.PI * 2);
                ctx.fillStyle = '#00bfff';
                ctx.fill();

                for (let j = i + 1; j < particles.length; j++) {
                    let p2 = particles[j];
                    let dx = p.x - p2.x;
                    let dy = p.y - p2.y;
                    let dist = Math.sqrt(dx * dx + dy * dy);
                    if (dist < connectDist) {
                        ctx.strokeStyle = 'rgba(0,191,255,' + (1 - dist / connectDist) + ')';
                        ctx.lineWidth = 1;
                        ctx.beginPath();
                        ctx.moveTo(p.x, p.y);
                        ctx.lineTo(p2.x, p2.y);
                        ctx.stroke();
                    }
                }
            }
            requestAnimationFrame(animate);
        }

        animate();
    </script>
"""

feed_html = base_css + """


<header style="display:flex; justify-content:space-between; align-items:center; padding:10px; background:#1877f2; color:white;">
  <div>
    AGSoto - <a href='/perfil' style="color:white;">{{user[1]}}</a> | <a href='/logout' style="color:white;">Salir</a>
  </div>
  <div>
    <input type="text" id="buscador" placeholder="Buscar usuarios..." style="padding:5px; border-radius:5px; border:none;">
    <div id="resultados" style="position:absolute; background:white; color:black; max-height:150px; overflow-y:auto; border:1px solid #ccc;"></div>
  </div>
</header>

<div class='container'>
<form method='post' enctype='multipart/form-data'>
<textarea name='texto' placeholder='¿Qué estás pensando?'></textarea>
<input type='file' name='imagen' accept='image/*'>
<button type='submit'>Publicar</button>
</form>
{% if error %}<div class='error'>{{error}}</div>{% endif %}

<h3>Solicitudes de amistad</h3>
{% for s in solicitudes %}
<div style='padding:5px; margin:5px; border:1px solid #ccc; border-radius:5px;'>
{{s[1]}} envió solicitud
<a href='/aceptar/{{s[0]}}'>✅</a>
<a href='/rechazar/{{s[0]}}'>❌</a>
</div>
{% endfor %}
</div>

{% for p in posts %}
<div class='container post'>
<img src='data:image/png;base64,{{p.foto}}' class='foto'>
<b><a href='/perfil/{{p.usuario_id}}'>{{p.nombre}}</a></b> 
<small>{{p.fecha}}</small><br>
<p>{{p.texto}}</p>
{% if p.imagen %}<img src='data:image/png;base64,{{p.imagen}}'>{% endif %}
<br>
<a href="#" class="like-btn" data-id="{{p.id}}">👍 Me gusta (<span id="likes-{{p.id}}">{{p.likes}}</span>)</a>

<div style='margin-top:10px;'>
<form method='post' action='/comentar/{{p.id}}'>
<input type='text' name='texto' placeholder='Escribe un comentario'>
<button type='submit' style='width:auto;padding:5px 10px;margin-top:5px;'>Comentar</button>
</form>

{% for c in p.comentarios %}
<div class='comentario'>
<img src='data:image/png;base64,{{c[2]}}' class='foto'>
<b><a href='/perfil/{{c[3]}}'>{{c[1]}}</a></b>: {{c[0]}}
{% if c[3] == user[0] %}
<a href='/eliminar_comentario/{{c[4]}}' style='color:red;margin-left:10px;text-decoration:none;'>🗑</a>
{% endif %}
</div>
{% endfor %}
</div>
</div>
{% endfor %}

<!-- Chat flotante -->
<div id="chat" style="position:fixed; bottom:0; left:0; width:250px; background:white; border:1px solid #ccc; border-radius:5px; display:flex; flex-direction:column; font-size:14px;">
<div id="chat-header" style="background:#1877f2; color:white; padding:5px; cursor:pointer;">Chat 🔽</div>
<div id="chat-body" style="flex:1; display:none; flex-direction:column; max-height:200px; overflow-y:auto; padding:5px;"></div>
<input type="text" id="chat-input" placeholder="Escribir mensaje..." style="display:none; border-top:1px solid #ccc; padding:5px;"/>
<script src="https://cdnjs.cloudflare.com/ajax/libs/socket.io/4.7.2/socket.io.min.js" integrity="sha512-..." crossorigin="anonymous"></script>
<script>
let socket = io();
let chatVisible = false;
if(friend_id){
    socket.emit("join", {"friend_id":friend_id});
}
document.getElementById("chat-header").onclick = function(){
    chatVisible = !chatVisible;
    document.getElementById("chat-body").style.display = chatVisible ? "flex" : "none";
    document.getElementById("chat-input").style.display = chatVisible ? "block" : "none";
}
document.getElementById("chat-input").addEventListener("keypress", function(e){
    if(e.key === "Enter"){
        let msg = this.value.trim();
        if(msg){
            socket.emit("send_message", {"friend_id":friend_id, "mensaje":msg});
            this.value = "";
        }
    }
});
socket.on("receive_message", function(data){
    if(data.de_id === friend_id || data.de_id === "{{user[0]}}"){
        let b = document.createElement("div");
        b.innerHTML = "<b>" + (data.de_id === "{{user[0]}}" ? "Yo" : "Amigo") + ":</b> " + data.mensaje;
        document.getElementById("chat-body").appendChild(b);
        document.getElementById("chat-body").scrollTop = document.getElementById("chat-body").scrollHeight;
    }
});
// Likes
document.querySelectorAll(".like-btn").forEach(btn => {
    btn.addEventListener("click", function(e){
        e.preventDefault();
        let pid = this.dataset.id;
        fetch("/like/" + pid)
            .then(res => res.json())
            .then(data => { if(data.likes !== undefined){document.getElementById("likes-" + pid).innerText = data.likes;} });
    });
});
</script>
<script>
const buscador = document.getElementById("buscador");
const resultados = document.getElementById("resultados");

buscador.addEventListener("input", function(){
    let q = this.value.trim();
    if(q.length < 1){
        resultados.innerHTML = "";
        return;
    }
    fetch("/buscar_usuarios?q=" + encodeURIComponent(q))
        .then(res => res.json())
        .then(data => {
            resultados.innerHTML = "";
            data.forEach(u => {
                let div = document.createElement("div");
                div.style.padding = "5px";
                div.style.cursor = "pointer";
                div.innerHTML = `<b>${u.nombre}</b> (${u.id})`;
                div.onclick = function(){
                    window.location.href = "/perfil/" + u.id;
                };
                resultados.appendChild(div);
            });
        });
});
</script>
"""

perfil_html = base_css + """
<header>{{user[1]}} | <a href='/feed'>Feed</a> | <a href='/logout'>Salir</a></header>
<div class='container'>
<h2>Mi Perfil</h2>
<img src='data:image/png;base64,{{user[3]}}' style='width:100px;height:100px;border-radius:50%;'><br>
<form method='post' enctype='multipart/form-data'>
<input type='text' name='nombre' value='{{user[1]}}' placeholder='Nombre'>
<input type='password' name='clave' placeholder='Nueva clave'>
<label>Foto de perfil:</label>
<input type='file' name='foto' accept='image/*'>
<button type='submit'>Actualizar</button>
</form>
<hr>
<h3>Notificaciones</h3>
{% for n in notis %}
<div style='background:#f0f2f5;padding:5px;margin:5px;border-radius:5px;'>
{{n[0]}} <small>{{n[1]}}</small>
</div>
{% endfor %}
<hr>
<h3>Mis publicaciones</h3>
{% for p in posts %}
<div class='container post'>
<p>{{p[1]}}</p>
{% if p[2] %}<img src='data:image/png;base64,{{p[2]}}'>{% endif %}
<small>{{p[3]}}</small><br>
<a href='/eliminar/{{p[0]}}'>🗑 Eliminar</a>
</div>
{% endfor %}
</div>

<!-- Chat flotante -->
<div id="chat" style="position:fixed; bottom:0; left:0; width:250px; background:white; border:1px solid #ccc; border-radius:5px; display:flex; flex-direction:column; font-size:14px;">
<div id="chat-header" style="background:#1877f2; color:white; padding:5px; cursor:pointer;">Chat 🔽</div>
<div id="chat-body" style="flex:1; display:none; flex-direction:column; max-height:200px; overflow-y:auto; padding:5px;"></div>
<input type="text" id="chat-input" placeholder="Escribir mensaje..." style="display:none; border-top:1px solid #ccc; padding:5px;"/>

<script src="https://cdnjs.cloudflare.com/ajax/libs/socket.io/4.7.2/socket.io.min.js" integrity="sha512-..." crossorigin="anonymous"></script>
<script>
let socket = io();
let chatVisible = false;
document.getElementById("chat-header").onclick = function(){
    chatVisible = !chatVisible;
    document.getElementById("chat-body").style.display = chatVisible ? "flex" : "none";
    document.getElementById("chat-input").style.display = chatVisible ? "block" : "none";
}

if(friend_id){
    socket.emit("join", {"friend_id":friend_id});
}

document.getElementById("chat-input").addEventListener("keypress", function(e){
    if(e.key === "Enter"){
        let msg = this.value.trim();
        if(msg){
            socket.emit("send_message", {"friend_id":friend_id, "mensaje":msg});
            this.value = "";
        }
    }
});

socket.on("receive_message", function(data){
    if(data.de_id === friend_id || data.de_id === "{{user[0]}}"){
        let b = document.createElement("div");
        b.innerHTML = "<b>" + (data.de_id === "{{user[0]}}" ? "Yo" : "Amigo") + ":</b> " + data.mensaje;
        document.getElementById("chat-body").appendChild(b);
        document.getElementById("chat-body").scrollTop = document.getElementById("chat-body").scrollHeight;
    }
});
</script>
"""
perfil_html_otro = base_css + """
<header><a href='/feed'>Feed</a> | <a href='/logout'>Salir</a></header>
<div class='container'>
<h2>Perfil de {{user[1]}}</h2>
<img src='data:image/png;base64,{{user[3]}}' style='width:100px;height:100px;border-radius:50%;'><br>
<b>Nombre:</b> {{user[1]}}<br>
<b>DNI:</b> {{user[0]}}<br>
</div>
<h3>Publicaciones</h3>
{% for p in posts %}
<div class='container post'>
<p>{{p[1]}}</p>
{% if p[2] %}<img src='data:image/png;base64,{{p[2]}}'>{% endif %}
<small>{{p[3]}}</small><br>
</div>
{% endfor %}

<!-- Chat flotante -->
<div id="chat" style="position:fixed; bottom:0; left:0; width:250px; background:white; border:1px solid #ccc; border-radius:5px; display:flex; flex-direction:column; font-size:14px;">
<div id="chat-header" style="background:#1877f2; color:white; padding:5px; cursor:pointer;">Chat 🔽</div>
<div id="chat-body" style="flex:1; display:none; flex-direction:column; max-height:200px; overflow-y:auto; padding:5px;"></div>
<input type="text" id="chat-input" placeholder="Escribir mensaje..." style="display:none; border-top:1px solid #ccc; padding:5px;"/>

<script src="https://cdnjs.cloudflare.com/ajax/libs/socket.io/4.7.2/socket.io.min.js" integrity="sha512-..." crossorigin="anonymous"></script>
<script>
let socket = io();
let chatVisible = false;
document.getElementById("chat-header").onclick = function(){
    chatVisible = !chatVisible;
    document.getElementById("chat-body").style.display = chatVisible ? "flex" : "none";
    document.getElementById("chat-input").style.display = chatVisible ? "block" : "none";
}


document.getElementById("chat-input").addEventListener("keypress", function(e){
    if(e.key === "Enter"){
        let msg = this.value.trim();
        if(msg){
            socket.emit("send_message", {"friend_id":friend_id, "mensaje":msg});
            this.value = "";
        }
    }
});

socket.on("receive_message", function(data){
    if(data.de_id === friend_id || data.de_id === "{{user[0]}}"){
        let b = document.createElement("div");
        b.innerHTML = "<b>" + (data.de_id === "{{user[0]}}" ? "Yo" : "Amigo") + ":</b> " + data.mensaje;
        document.getElementById("chat-body").appendChild(b);
        document.getElementById("chat-body").scrollTop = document.getElementById("chat-body").scrollHeight;
    }
});
</script>
"""
# ------------------ RUN ------------------
if __name__ == "__main__":
    socketio.run(app, host="0.0.0.0", port=5000, debug=True)
