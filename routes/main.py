import os
import json
import uuid
import smtplib
import random
import unicodedata
from datetime import datetime, date
from flask import Blueprint, jsonify, render_template, request, redirect, url_for, session, flash
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from database.db import mysql
from itertools import groupby

# Intentar cargar configuración de correo desde config_email.py o desde variables de entorno
try:
    import config_email as email_conf
    EMAIL_SENDER = getattr(email_conf, "EMAIL_SENDER", os.getenv("EMAIL_SENDER"))
    EMAIL_PASSWORD = getattr(email_conf, "EMAIL_PASSWORD", os.getenv("EMAIL_PASSWORD"))
    SMTP_SERVER = getattr(email_conf, "SMTP_SERVER", os.getenv("SMTP_SERVER", "smtp.gmail.com"))
    SMTP_PORT = getattr(email_conf, "SMTP_PORT", int(os.getenv("SMTP_PORT", 587)))
except Exception:
    EMAIL_SENDER = os.getenv("EMAIL_SENDER")
    EMAIL_PASSWORD = os.getenv("EMAIL_PASSWORD")
    SMTP_SERVER = os.getenv("SMTP_SERVER", "smtp.gmail.com")
    SMTP_PORT = int(os.getenv("SMTP_PORT", 587))

main_bp = Blueprint('main', __name__)

# --- CARGAR DATOS DEL ARCHIVO JSON ---
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_FILE_PATH = os.path.join(BASE_DIR, '..', 'data', 'latam_data.json')

LATAM_DATA = []
VALID_COUNTRIES = {}
VALID_CITIES = {}

def normalize_text(text):
    if text is None:
        return ''
    text = str(text).lower().strip()
    text = unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode('utf-8')
    return text

def load_data():
    global LATAM_DATA, VALID_COUNTRIES, VALID_CITIES
    LATAM_DATA = []
    VALID_COUNTRIES = {}
    VALID_CITIES = {}
    try:
        with open(DATA_FILE_PATH, 'r', encoding='utf-8') as f:
            LATAM_DATA = json.load(f)
            for pais_entry in LATAM_DATA:
                pais_name = pais_entry.get('pais')
                norm_pais = normalize_text(pais_name)
                VALID_COUNTRIES[norm_pais] = {
                    "original_name": pais_name,
                    "ciudades": []
                }
                for ciudad in pais_entry.get('ciudades', []):
                    ciudad_nombre = ciudad.get('nombre')
                    norm_ciudad = normalize_text(ciudad_nombre)
                    hoteles = ciudad.get('hoteles', [])
                    VALID_CITIES[norm_ciudad] = {
                        "original_name": ciudad_nombre,
                        "hoteles": hoteles,
                        "pais": pais_name
                    }
                    VALID_COUNTRIES[norm_pais]['ciudades'].append(ciudad_nombre)
    except Exception as e:
        print(f"Error cargando JSON: {e}")
        LATAM_DATA = []
        VALID_COUNTRIES = {}
        VALID_CITIES = {}

# Cargar datos al iniciar
load_data()

def format_input_title(text):
    if text:
        return str(text).strip().title()
    return text

# -----------------------
# FUNCIONES DE CORREO
# -----------------------
def enviar_correo(destinatario, asunto, mensaje_html):
    """
    Envía un correo HTML simple. Devuelve True si se envió correctamente, False en caso de error.
    Asegúrate de rellenar EMAIL_SENDER y EMAIL_PASSWORD en config_email.py o en variables de entorno.
    """
    if not EMAIL_SENDER or not EMAIL_PASSWORD:
        # No hay credenciales configuradas
        print("Credenciales de correo no configuradas (EMAIL_SENDER/EMAIL_PASSWORD).")
        return False

    try:
        msg = MIMEMultipart()
        msg['From'] = EMAIL_SENDER
        msg['To'] = destinatario
        msg['Subject'] = asunto
        msg.attach(MIMEText(mensaje_html, 'html'))

        server = smtplib.SMTP(SMTP_SERVER, SMTP_PORT)
        server.ehlo()
        server.starttls()
        server.login(EMAIL_SENDER, EMAIL_PASSWORD)
        server.sendmail(EMAIL_SENDER, destinatario, msg.as_string())
        server.quit()
        return True
    except Exception as e:
        # Puedes loggear e imprimir para depuración; en producción usar un logger
        print(f"Error enviando correo a {destinatario}: {e}")
        return False

# -----------------------
# RUTAS DE AUTENTICACIÓN
# -----------------------
@main_bp.route("/")
def index():
    return render_template('index.html')

@main_bp.route("/register", methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = format_input_title(request.form['username'])
        email = request.form['email'].lower().strip()
        password = request.form['password']

        if not (6 <= len(password) <= 9):
            flash('La contraseña debe tener entre 6 y 9 caracteres.', 'danger')
            return render_template('register.html')

        conn = mysql.connection
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM usuarios WHERE username = %s OR email = %s", (username, email))
        if cursor.fetchone():
            flash('El nombre de usuario o el correo ya están en uso.', 'danger')
            cursor.close()
            return render_template('register.html')

        cursor.execute("INSERT INTO usuarios (username, email, password) VALUES (%s, %s, %s)", 
                       (username, email, password))
        conn.commit()
        cursor.close()
        
        flash('Registro exitoso. Inicia sesión.', 'success')
        return redirect(url_for('main.login'))
        
    return render_template('register.html')

@main_bp.route("/login", methods=['GET', 'POST'])
def login():
    """
    Login ahora genera un código OTP y lo envía por correo al email del usuario
    si las credenciales son correctas. Luego redirige a /verify para que el usuario
    introduzca el código recibido por correo.
    """
    if request.method == 'POST':
        email = request.form['email'].lower().strip()
        password = request.form['password']

        conn = mysql.connection
        cursor = conn.cursor(dictionary=True)
        # Obtener también el email guardado en la BD
        cursor.execute("SELECT id, username, password, email FROM usuarios WHERE email = %s AND password = %s", (email, password))
        user = cursor.fetchone()
        cursor.close()

        if user:
            # Generar código OTP y guardarlo en sesión temporalmente
            codigo = str(random.randint(100000, 999999))
            session['temp_user_id'] = user['id']
            session['temp_username'] = user['username']
            session['auth_code'] = codigo
            session['auth_email'] = user['email']  # Guardar email asociado por seguridad

            # Preparar mensaje (HTML simple)
            asunto = "Código de verificación - Travel Planner"
            mensaje_html = f"""
            <p>Hola <strong>{user['username']}</strong>,</p>
            <p>Tu código de verificación para iniciar sesión es:</p>
            <h2 style="letter-spacing:4px;">{codigo}</h2>
            <p>Si no solicitaste este código, ignora este correo.</p>
            """

            enviado = enviar_correo(user['email'], asunto, mensaje_html)
            if enviado:
                flash('Código enviado a tu correo. Revisa tu bandeja (y la carpeta de spam).', 'info')
            else:
                flash('No se pudo enviar el correo con el código. Comprueba la configuración del correo.', 'warning')
                # Nota: Aun así redirigimos a la pantalla de verificación para permitir ingreso manual en caso de que el correo llegue
            return redirect(url_for('main.verify'))
        else:
            flash('Credenciales incorrectas.', 'danger')

    return render_template('login.html')

@main_bp.route("/verify", methods=['GET', 'POST'])
def verify():
    if 'temp_user_id' not in session:
        return redirect(url_for('main.login'))

    if request.method == 'POST':
        # Comprobar código
        if request.form['code'] == session.get('auth_code'):
            # Autenticación exitosa -> establecer sesión definitiva
            session['user_id'] = session['temp_user_id']
            session['username'] = session['temp_username']
            # Limpiar datos temporales
            session.pop('temp_user_id', None)
            session.pop('temp_username', None)
            session.pop('auth_code', None)
            session.pop('auth_email', None)
            flash('Verificación exitosa. Bienvenido.', 'success')
            return redirect(url_for('main.dashboard'))
        else:
            flash('Código incorrecto.', 'danger')
    return render_template('verify.html')

@main_bp.route("/logout")
def logout():
    session.clear()
    flash('Sesión cerrada.', 'info')
    return redirect(url_for('main.index'))

# -----------------------
# DASHBOARD Y VIAJES
# -----------------------
@main_bp.route("/dashboard")
def dashboard():
    if 'username' not in session:
        return redirect(url_for('main.login'))

    conn = mysql.connection
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT * FROM viajes WHERE usuario_username = %s ORDER BY fecha_creacion DESC", (session['username'],))
    trips = cursor.fetchall()
    cursor.close()
    return render_template('dashboard.html', trips=trips)

@main_bp.route("/delete-trips", methods=['GET', 'POST'])
def delete_trips():
    if 'username' not in session:
        return redirect(url_for('main.login'))

    if request.method == 'POST':
        trip_ids = request.form.getlist('trip_ids')
        if not trip_ids:
            flash('No se seleccionaron viajes para eliminar.', 'warning')
            return redirect(url_for('main.delete_trips'))

        conn = mysql.connection
        cursor = conn.cursor()
        placeholders = ','.join(['%s'] * len(trip_ids))
        cursor.execute(f"DELETE FROM viajes WHERE id IN ({placeholders}) AND usuario_username = %s", trip_ids + [session['username']])
        deleted_count = cursor.rowcount
        conn.commit()
        cursor.close()
        flash(f'Se eliminaron {deleted_count} viaje(s).', 'success')
        return redirect(url_for('main.dashboard'))

    # GET
    conn = mysql.connection
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT * FROM viajes WHERE usuario_username = %s ORDER BY fecha_creacion DESC", (session['username'],))
    trips = cursor.fetchall()
    cursor.close()
    return render_template('delete_trips.html', trips=trips)

@main_bp.route("/edit-trip/<string:trip_id>", methods=['GET', 'POST'])
def edit_trip(trip_id):
    if 'username' not in session:
        return redirect(url_for('main.login'))

    conn = mysql.connection
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT * FROM viajes WHERE id = %s AND usuario_username = %s", (trip_id, session['username']))
    trip = cursor.fetchone()
    cursor.close()

    if not trip:
        flash('Viaje no encontrado o no autorizado.', 'danger')
        return redirect(url_for('main.dashboard'))

    if request.method == 'POST':
        pais_seleccionado = request.form.get('pais_seleccionado', '').strip()
        ciudad_seleccionada = request.form.get('ciudad_seleccionada', '').strip()
        hotel_seleccionado = request.form.get('hotel_seleccionado', '').strip()
        nombre_viaje = format_input_title(request.form.get('nombre_viaje', ''))
        fecha_inicio_str = request.form.get('fecha_inicio')
        fecha_fin_str = request.form.get('fecha_fin')

        context = {
            'selected_country': pais_seleccionado,
            'selected_city': ciudad_seleccionada,
            'selected_hotel': hotel_seleccionado,
            'trip': trip
        }

        # Validaciones país/ciudad/hotel
        if not pais_seleccionado:
            flash('Selecciona un país.', 'danger')
            return render_template('edit_trip.html', **context)
        norm_pais = normalize_text(pais_seleccionado)
        if norm_pais not in VALID_COUNTRIES:
            flash(f'El país "{pais_seleccionado}" no es válido.', 'danger')
            return render_template('edit_trip.html', **context)

        if not ciudad_seleccionada:
            flash('Selecciona una ciudad.', 'danger')
            return render_template('edit_trip.html', **context)
        norm_ciudad = normalize_text(ciudad_seleccionada)
        if norm_ciudad not in VALID_CITIES:
            flash(f'La ciudad "{ciudad_seleccionada}" no está en nuestra lista.', 'danger')
            return render_template('edit_trip.html', **context)
        ciudad_info = VALID_CITIES[norm_ciudad]
        if normalize_text(ciudad_info.get('pais', '')) != norm_pais:
            flash(f'La ciudad "{ciudad_seleccionada}" no pertenece al país "{pais_seleccionado}".', 'danger')
            return render_template('edit_trip.html', **context)

        if hotel_seleccionado:
            if hotel_seleccionado not in ciudad_info.get('hoteles', []):
                flash(f'El hotel "{hotel_seleccionado}" no es válido para "{ciudad_seleccionada}".', 'danger')
                return render_template('edit_trip.html', **context)

        # Validación de fechas
        if not fecha_inicio_str or not fecha_fin_str:
            flash('Las fechas de inicio y fin son obligatorias.', 'danger')
            return render_template('edit_trip.html', **context)

        def validate_date_string(dstr):
            if not isinstance(dstr, str) or not dstr:
                raise ValueError("Fecha vacía")
            parts = dstr.split('-')
            if len(parts) != 3:
                raise ValueError("Formato inválido")
            year_part = parts[0]
            if len(year_part) != 4 or not year_part.isdigit():
                raise ValueError("Año inválido (debe ser de 4 dígitos)")
            year_int = int(year_part)
            if year_int < 2025 or year_int > 9999:
                raise ValueError("Año fuera de rango (debe ser >= 2025)")
            try:
                dt = datetime.strptime(dstr, '%Y-%m-%d').date()
            except Exception as e:
                raise ValueError("Formato de fecha inválido") from e
            return dt

        try:
            fecha_inicio = validate_date_string(fecha_inicio_str)
            fecha_fin = validate_date_string(fecha_fin_str)
        except ValueError as ve:
            flash(str(ve), 'danger')
            return render_template('edit_trip.html', **context)

        MIN_DATE = date(2025, 10, 1)
        if fecha_inicio < MIN_DATE:
            flash(f'La fecha de inicio no puede ser anterior al {MIN_DATE.strftime("%d/%m/%Y")}.', 'danger')
            return render_template('edit_trip.html', **context)
        if fecha_fin < fecha_inicio:
            flash('La fecha de fin no puede ser anterior a la fecha de inicio.', 'danger')
            return render_template('edit_trip.html', **context)

        if not nombre_viaje:
            nombre_viaje = f"Viaje a {ciudad_seleccionada}"
            if hotel_seleccionado:
                nombre_viaje += f" - {hotel_seleccionado}"

        try:
            conn = mysql.connection
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE viajes SET nombre = %s, ubicacion = %s, destino = %s, fecha_inicio = %s, fecha_fin = %s
                WHERE id = %s AND usuario_username = %s
            """, (nombre_viaje, ciudad_seleccionada, hotel_seleccionado, fecha_inicio, fecha_fin, trip_id, session['username']))

            conn.commit()
            cursor.close()
            flash('¡Viaje actualizado!', 'success')
            return redirect(url_for('main.dashboard'))
        except Exception as e:
            flash(f'Error al actualizar el viaje: {e}', 'danger')
            return render_template('edit_trip.html', **context)

    # GET: pre-fill the form
    city_norm = normalize_text(trip.get('ubicacion', ''))
    pais = VALID_CITIES.get(city_norm, {}).get('pais', '')
    context = {
        'selected_country': pais,
        'selected_city': trip.get('ubicacion'),
        'selected_hotel': trip.get('destino'),
        'trip': trip
    }
    return render_template('edit_trip.html', **context)

@main_bp.route("/create-trip", methods=['GET', 'POST'])
def create_trip():
    if 'username' not in session: return redirect(url_for('main.login'))

    if request.method == 'POST':
        pais_seleccionado = request.form.get('pais_seleccionado', '').strip()
        ciudad_seleccionada = request.form.get('ciudad_seleccionada', '').strip()
        hotel_seleccionado = request.form.get('hotel_seleccionado', '').strip()
        nombre_viaje = format_input_title(request.form.get('nombre_viaje', ''))
        fecha_inicio_str = request.form.get('fecha_inicio')
        fecha_fin_str = request.form.get('fecha_fin')
        
        context = {
            'selected_country': pais_seleccionado,
            'selected_city': ciudad_seleccionada,
            'selected_hotel': hotel_seleccionado
        }

        # Validaciones país/ciudad/hotel
        if not pais_seleccionado:
            flash('Selecciona un país.', 'danger')
            return render_template('create_trip.html', **context)
        norm_pais = normalize_text(pais_seleccionado)
        if norm_pais not in VALID_COUNTRIES:
            flash(f'El país "{pais_seleccionado}" no es válido.', 'danger')
            return render_template('create_trip.html', **context)

        if not ciudad_seleccionada:
            flash('Selecciona una ciudad.', 'danger')
            return render_template('create_trip.html', **context)
        norm_ciudad = normalize_text(ciudad_seleccionada)
        if norm_ciudad not in VALID_CITIES:
            flash(f'La ciudad "{ciudad_seleccionada}" no está en nuestra lista.', 'danger')
            return render_template('create_trip.html', **context)
        ciudad_info = VALID_CITIES[norm_ciudad]
        if normalize_text(ciudad_info.get('pais', '')) != norm_pais:
            flash(f'La ciudad "{ciudad_seleccionada}" no pertenece al país "{pais_seleccionado}".', 'danger')
            return render_template('create_trip.html', **context)

        if hotel_seleccionado:
            if hotel_seleccionado not in ciudad_info.get('hoteles', []):
                flash(f'El hotel "{hotel_seleccionado}" no es válido para "{ciudad_seleccionada}".', 'danger')
                return render_template('create_trip.html', **context)

        # Validación de fechas
        if not fecha_inicio_str or not fecha_fin_str:
            flash('Las fechas de inicio y fin son obligatorias.', 'danger')
            return render_template('create_trip.html', **context)

        def validate_date_string(dstr):
            if not isinstance(dstr, str) or not dstr:
                raise ValueError("Fecha vacía")
            parts = dstr.split('-')
            if len(parts) != 3:
                raise ValueError("Formato inválido")
            year_part = parts[0]
            if len(year_part) != 4 or not year_part.isdigit():
                raise ValueError("Año inválido (debe ser de 4 dígitos)")
            year_int = int(year_part)
            if year_int < 2025 or year_int > 9999:
                raise ValueError("Año fuera de rango (debe ser >= 2025)")
            try:
                dt = datetime.strptime(dstr, '%Y-%m-%d').date()
            except Exception as e:
                raise ValueError("Formato de fecha inválido") from e
            return dt

        try:
            fecha_inicio = validate_date_string(fecha_inicio_str)
            fecha_fin = validate_date_string(fecha_fin_str)
        except ValueError as ve:
            flash(str(ve), 'danger')
            return render_template('create_trip.html', **context)

        MIN_DATE = date(2025, 10, 1)
        if fecha_inicio < MIN_DATE:
            flash(f'La fecha de inicio no puede ser anterior al {MIN_DATE.strftime("%d/%m/%Y")}.', 'danger')
            return render_template('create_trip.html', **context)
        if fecha_fin < fecha_inicio:
            flash('La fecha de fin no puede ser anterior a la fecha de inicio.', 'danger')
            return render_template('create_trip.html', **context)

        if not nombre_viaje:
            nombre_viaje = f"Viaje a {ciudad_seleccionada}"
            if hotel_seleccionado:
                nombre_viaje += f" - {hotel_seleccionado}"

        try:
            trip_id = str(uuid.uuid4())
            conn = mysql.connection
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO viajes (id, usuario_username, nombre, ubicacion, destino, fecha_inicio, fecha_fin) 
                VALUES (%s, %s, %s, %s, %s, %s, %s)
            """, (trip_id, session['username'], nombre_viaje, ciudad_seleccionada, hotel_seleccionado, fecha_inicio, fecha_fin))
            
            conn.commit()
            cursor.close()
            flash('¡Viaje creado!', 'success')
            return redirect(url_for('main.create_checklist', trip_id=trip_id))
        except Exception as e:
            flash(f'Error al guardar el viaje: {e}', 'danger')
            return render_template('create_trip.html', **context)

    return render_template('create_trip.html')


# --- CHECKLIST ---
@main_bp.route("/create-checklist/<string:trip_id>", methods=['GET', 'POST'])
def create_checklist(trip_id):
    if 'username' not in session:
        return redirect(url_for('main.login'))

    conn = mysql.connection
    # Usamos un cursor con diccionario para leer datos del viaje
    read_cursor = conn.cursor(dictionary=True)
    
    # Verificar que el viaje pertenece al usuario
    read_cursor.execute("SELECT * FROM viajes WHERE id = %s AND usuario_username = %s", (trip_id, session['username']))
    trip = read_cursor.fetchone()
    
    if not trip:
        flash('Viaje no encontrado o no autorizado.', 'danger')
        read_cursor.close()
        return redirect(url_for('main.dashboard'))

    if request.method == 'POST':
        new_items_text = request.form.getlist('items')
        
        # 1. Obtener el estado actual de los items para preservar el 'completado'
        # Usamos el read_cursor que ya está abierto y es de tipo diccionario
        read_cursor.execute("SELECT item, completado FROM checklist WHERE viaje_id = %s", (trip_id,))
        current_items = read_cursor.fetchall()
        old_status = {row['item']: row['completado'] for row in current_items}
        
        # Usamos un cursor estándar para escribir en la BD
        write_cursor = conn.cursor()
        
          # 2. Borrar checklist anterior para este viaje (más simple que hacer diff)
        write_cursor.execute("DELETE FROM checklist WHERE viaje_id = %s", (trip_id,))
        
         # 3. Insertar los nuevos items, preservando el estado si existían
        item_values = []
        for item_text in new_items_text:
            stripped_text = item_text.strip()
            if stripped_text: # Ignorar items vacíos
                item_id = str(uuid.uuid4())
                  # Preservar el estado 'completado' si el item ya existía
                is_completed = old_status.get(stripped_text, False)
                item_values.append((item_id, trip_id, stripped_text, is_completed))
        
        if item_values:
            write_cursor.executemany(
                "INSERT INTO checklist (id, viaje_id, item, completado) VALUES (%s, %s, %s, %s)",
                item_values
            )
        
        conn.commit()
        write_cursor.close()
        read_cursor.close()
        
        flash('Checklist guardada exitosamente.', 'success')
        # Redirigir al dashboard después de guardar el checklist.
        return redirect(url_for('main.dashboard'))

    # GET: Mostrar el checklist existente si lo hay
    read_cursor.execute("SELECT item FROM checklist WHERE viaje_id = %s", (trip_id,))
    checklist_items = [row['item'] for row in read_cursor.fetchall()]
    read_cursor.close()
    
    return render_template('create_checklist.html', trip=trip, trip_id=trip_id, checklist_items=checklist_items)


@main_bp.route("/view-checklist/<string:trip_id>", methods=['GET'])
def view_checklist(trip_id):
    if 'username' not in session:
        return redirect(url_for('main.login'))

    conn = mysql.connection
    cursor = conn.cursor(dictionary=True)
    
    # Verificar que el viaje pertenece al usuario
    cursor.execute("SELECT * FROM viajes WHERE id = %s AND usuario_username = %s", (trip_id, session['username']))
    trip = cursor.fetchone()
    
    if not trip:
        flash('Viaje no encontrado o no autorizado.', 'danger')
        cursor.close()
        return redirect(url_for('main.dashboard'))

    # Obtener los items del checklist para este viaje
    cursor.execute("SELECT id, item, completado FROM checklist WHERE viaje_id = %s ORDER BY fecha_creacion", (trip_id,))
    checklist_items = cursor.fetchall()
    cursor.close()
    
    return render_template('view_checklist.html', trip=trip, checklist_items=checklist_items)

@main_bp.route("/update-checklist/<string:trip_id>", methods=['POST'])
def update_checklist(trip_id):
    if 'username' not in session:
        return redirect(url_for('main.login'))

    conn = mysql.connection
    cursor = conn.cursor()

    completed_ids = request.form.getlist('completed_items')

    cursor.execute("UPDATE checklist SET completado = FALSE WHERE viaje_id = %s", (trip_id,))
    if completed_ids:
        placeholders = ','.join(['%s'] * len(completed_ids))
        cursor.execute(f"UPDATE checklist SET completado = TRUE WHERE viaje_id = %s AND id IN ({placeholders})", [trip_id] + completed_ids)

    conn.commit()
    cursor.close()
    flash('Checklist actualizada.', 'success')
    return redirect(url_for('main.view_checklist', trip_id=trip_id))

# --- APIs DINÁMICAS (AJAX) ---
@main_bp.route("/api/get-countries")
def get_countries():
    countries = sorted([info["original_name"] for info in VALID_COUNTRIES.values()])
    return jsonify([{"name": c} for c in countries])

@main_bp.route("/api/get-cities-by-country/<pais>")
def get_cities_by_country(pais):
    norm_pais = normalize_text(pais)
    if norm_pais in VALID_COUNTRIES:
        ciudades = VALID_COUNTRIES[norm_pais].get('ciudades', [])
        return jsonify({"ciudades": ciudades})
    return jsonify({"ciudades": []}), 404

@main_bp.route("/api/get-hotels/<city_name>")
def get_hotels(city_name):
    normalized_city_name = normalize_text(city_name)
    if normalized_city_name in VALID_CITIES:
        return jsonify({"hoteles": VALID_CITIES[normalized_city_name]["hoteles"]})
    return jsonify({"hoteles": []}), 404

# --- ACTIVIDADES ---
@main_bp.route("/activities-list/<string:trip_id>", methods=['GET', 'POST'])
def activities_list(trip_id):
    if 'username' not in session: return redirect(url_for('main.login'))

    conn = mysql.connection
    cursor = conn.cursor(dictionary=True)
    username = session['username']

    cursor.execute("SELECT * FROM viajes WHERE id=%s AND usuario_username=%s", (trip_id, username))
    trip = cursor.fetchone()
    if not trip: 
        flash('Viaje no encontrado o no autorizado.', 'danger')
        cursor.close()
        return redirect(url_for('main.dashboard'))

    if request.method == 'POST':
        # Actualizar estado de 'completada'
        completed_ids = request.form.getlist('completed_ids')
        
        # Primero, desmarcar todas las de este viaje
        update_cursor = conn.cursor()
        update_cursor.execute("UPDATE actividades SET completada = FALSE WHERE viaje_id = %s", (trip_id,))
        
        # Luego, marcar solo las seleccionadas
        if completed_ids:
            placeholders = ','.join(['%s'] * len(completed_ids))
            query = f"UPDATE actividades SET completada = TRUE WHERE viaje_id = %s AND id IN ({placeholders})"
            update_cursor.execute(query, [trip_id] + completed_ids)
        
        conn.commit()
        update_cursor.close()
        flash('Estado de las actividades actualizado.', 'success')
        return redirect(url_for('main.activities_list', trip_id=trip_id))

    cursor.execute("SELECT * FROM actividades WHERE viaje_id=%s ORDER BY fecha, hora", (trip_id,))
    activities = cursor.fetchall()
    cursor.close()

    return render_template('activities_list.html', trip=trip, activities=activities, trip_id=trip_id)

@main_bp.route("/schedule/<string:trip_id>")
def schedule_view(trip_id):
    if 'username' not in session:
        return redirect(url_for('main.login'))

    conn = mysql.connection
    cursor = conn.cursor(dictionary=True)

    # Verificar que el viaje pertenece al usuario
    cursor.execute("SELECT * FROM viajes WHERE id = %s AND usuario_username = %s", (trip_id, session['username']))
    trip = cursor.fetchone()
    if not trip:
        flash('Viaje no encontrado o no autorizado.', 'danger')
        cursor.close()
        return redirect(url_for('main.dashboard'))

    # Obtener todas las actividades ordenadas por fecha y luego por hora
    cursor.execute("SELECT * FROM actividades WHERE viaje_id = %s AND fecha IS NOT NULL ORDER BY fecha, hora", (trip_id,))
    activities = cursor.fetchall()
    cursor.close()

    # Agrupar actividades por día para la VISTA DE TARJETAS
    activities_by_day = {date: list(group) for date, group in groupby(activities, key=lambda x: x['fecha'])}

    # Preparar eventos para la VISTA DE CALENDARIO (FullCalendar)
    calendar_events = []
    for activity in activities:
        start_datetime = datetime.combine(activity['fecha'], datetime.min.time())
        if activity['hora']:
            start_datetime += activity['hora']
        
        title = activity['descripcion'].split(':', 1)[0].strip()
        description = activity['descripcion'].split(':', 1)[1].strip() if ':' in activity['descripcion'] else ''

        calendar_events.append({
            'title': title,
            'start': start_datetime.isoformat(),
            'extendedProps': {
                'description': description,
                'location': activity.get('ubicacion_actividad'),
                'cost': float(activity.get('costo', 0))
            },
            'allDay': False if activity['hora'] else True
        })

    return render_template(
        'schedule_view.html', 
        trip=trip, 
        activities_by_day=activities_by_day, 
        calendar_events=json.dumps(calendar_events),
        trip_id=trip_id
    )

@main_bp.route("/edit-activity/<string:activity_id>", methods=['GET', 'POST'])
def edit_activity(activity_id):
    if 'username' not in session: return redirect(url_for('main.login'))

    conn = mysql.connection
    cursor = conn.cursor(dictionary=True)
    
    # Verificar que la actividad pertenece al usuario logueado (JOIN con viajes)
    cursor.execute("""
        SELECT a.*, v.usuario_username, v.fecha_inicio, v.fecha_fin
        FROM actividades a JOIN viajes v ON a.viaje_id = v.id 
        WHERE a.id = %s AND v.usuario_username = %s
    """, (activity_id, session['username']))
    activity = cursor.fetchone()

    if not activity:
        flash('Actividad no encontrada o no autorizada.', 'danger')
        cursor.close()
        return redirect(url_for('main.dashboard'))

    if request.method == 'POST':
        nombre = format_input_title(request.form['nombre_actividad'])
        ciudad_actividad = format_input_title(request.form.get('ciudad_actividad'))
        fecha_hora_str = request.form['fecha_hora']
        desc = request.form['descripcion']
        costo = request.form.get('costo', 0.00)
        completada = True if request.form.get('completada') == '1' else False

        if not fecha_hora_str or not desc or not nombre:
             flash('Faltan campos obligatorios (Nombre, Fecha/Hora, Descripción).', 'danger')
             cursor.close()
             return render_template('edit_activity.html', activity=activity)
        
        try:
            # --- VALIDACIÓN DE FECHA ---
            fecha_actividad = datetime.fromisoformat(fecha_hora_str.replace('T', ' ')).date()
            if not (activity['fecha_inicio'] <= fecha_actividad <= activity['fecha_fin']):
                flash(
                    f"La fecha de la actividad debe estar entre el inicio ({activity['fecha_inicio'].strftime('%d/%m/%Y')}) "
                    f"y el fin ({activity['fecha_fin'].strftime('%d/%m/%Y')}) del viaje.", 
                    'danger'
                )
                cursor.close()
                return render_template('edit_activity.html', activity=activity)
            # --- FIN VALIDACIÓN ---
            
            fecha_dt = datetime.fromisoformat(fecha_hora_str.replace('T', ' '))
            descripcion_completa = f"{nombre}: {desc}"

            write_cursor = conn.cursor()
            write_cursor.execute("""
                UPDATE actividades 
                SET fecha=%s, hora=%s, descripcion=%s, ubicacion_actividad=%s, costo=%s, completada=%s
                WHERE id=%s
            """, (fecha_dt.date(), fecha_dt.time(), descripcion_completa, ciudad_actividad, costo, completada, activity_id))
            
            conn.commit()
            write_cursor.close()
            cursor.close()
            flash('Actividad actualizada exitosamente.', 'success')
            return redirect(url_for('main.activities_list', trip_id=activity['viaje_id']))

        except Exception as e:
            flash(f'Error al actualizar la actividad: {e}', 'danger')
            cursor.close()
            return render_template('edit_activity.html', activity=activity)

    # GET
    cursor.close()
    return render_template('edit_activity.html', activity=activity)

@main_bp.route("/delete-activities/<string:trip_id>", methods=['GET', 'POST'])
def delete_activities(trip_id):
    if 'username' not in session:
        return redirect(url_for('main.login'))

    conn = mysql.connection
    cursor = conn.cursor(dictionary=True)
    
    # Verificar que el viaje pertenece al usuario
    cursor.execute("SELECT * FROM viajes WHERE id = %s AND usuario_username = %s", (trip_id, session['username']))
    trip = cursor.fetchone()
    if not trip:
        flash('Viaje no encontrado o no autorizado.', 'danger')
        cursor.close()
        return redirect(url_for('main.dashboard'))

    if request.method == 'POST':
        activity_ids = request.form.getlist('activity_ids')
        if not activity_ids:
            flash('No se seleccionaron actividades para eliminar.', 'warning')
            return redirect(url_for('main.delete_activities', trip_id=trip_id))

        write_cursor = conn.cursor()
        placeholders = ','.join(['%s'] * len(activity_ids))
        # Se añade la condición viaje_id para seguridad extra
        query = f"DELETE FROM actividades WHERE id IN ({placeholders}) AND viaje_id = %s"
        write_cursor.execute(query, activity_ids + [trip_id])
        deleted_count = write_cursor.rowcount
        conn.commit()
        write_cursor.close()
        flash(f'Se eliminaron {deleted_count} actividad(es).', 'success')
        return redirect(url_for('main.activities_list', trip_id=trip_id))

    # GET
    cursor.execute("SELECT * FROM actividades WHERE viaje_id = %s ORDER BY fecha, hora", (trip_id,))
    activities = cursor.fetchall()
    cursor.close()
    return render_template('delete_activities.html', trip=trip, activities=activities, trip_id=trip_id)

@main_bp.route("/create-activity/<string:trip_id>", methods=['GET', 'POST'])
def create_activity(trip_id):
    if 'username' not in session:
        return redirect(url_for('main.login'))

    conn = mysql.connection
    cursor = conn.cursor(dictionary=True)

    # Verificar que el viaje pertenece al usuario y obtener sus datos
    cursor.execute("SELECT * FROM viajes WHERE id = %s AND usuario_username = %s", (trip_id, session['username']))
    trip = cursor.fetchone()
    if not trip:
        flash('Viaje no encontrado o no autorizado.', 'danger')
        cursor.close()
        return redirect(url_for('main.dashboard'))

    if request.method == 'POST':
        nombre = format_input_title(request.form['nombre_actividad'])
        ciudad_actividad = format_input_title(request.form.get('ciudad'))
        fecha_hora_str = request.form['fecha_hora']
        desc = request.form['descripcion']
        costo = request.form.get('costo', 0.00)
        completada = True if request.form.get('completada') == '1' else False
        
        if not fecha_hora_str or not desc or not nombre:
            flash('Faltan campos obligatorios para la actividad (Nombre, Fecha/Hora, Descripción).', 'danger')
            cursor.close()
            return render_template('create_activity.html', trip=trip, trip_id=trip_id)

        try:
            # --- VALIDACIÓN DE FECHA ---
            fecha_actividad = datetime.fromisoformat(fecha_hora_str.replace('T', ' ')).date()
            if not (trip['fecha_inicio'] <= fecha_actividad <= trip['fecha_fin']):
                flash(
                    f"La fecha de la actividad debe estar entre el inicio ({trip['fecha_inicio'].strftime('%d/%m/%Y')}) "
                    f"y el fin ({trip['fecha_fin'].strftime('%d/%m/%Y')}) del viaje.", 
                    'danger'
                )
                cursor.close()
                return render_template('create_activity.html', trip=trip, trip_id=trip_id)
            # --- FIN VALIDACIÓN ---

            fecha_dt = datetime.fromisoformat(fecha_hora_str.replace('T', ' '))
            
            activity_id = str(uuid.uuid4()) 
            write_cursor = conn.cursor()
            
            descripcion_completa = f"{nombre}: {desc}"
            write_cursor.execute("""
                INSERT INTO actividades (id, viaje_id, fecha, hora, descripcion, ubicacion_actividad, costo, completada)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """, (activity_id, trip_id, fecha_dt.date(), fecha_dt.time(), descripcion_completa, ciudad_actividad, costo, completada))
            
            conn.commit()
            write_cursor.close()
            cursor.close()
            flash('Actividad guardada exitosamente.', 'success')
            return redirect(url_for('main.activities_list', trip_id=trip_id))

        except Exception as e:
            flash(f'Error al guardar la actividad: {e}', 'danger')
            cursor.close()
            return render_template('create_activity.html', trip=trip, trip_id=trip_id)

    # GET
    cursor.close()
    return render_template('create_activity.html', trip=trip, trip_id=trip_id)
