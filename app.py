from flask import Flask
from database.db import init_db


def format_date_es(dt):
    """
    Filtro de Jinja2 para formatear una fecha en español, independientemente del locale.
    Esto evita problemas de configuración de entorno en diferentes sistemas operativos.
    """
    if not dt:
        return ""
    
    # Diccionarios para la traducción manual
    meses = {
        "January": "Enero", "February": "Febrero", "March": "Marzo",
        "April": "Abril", "May": "Mayo", "June": "Junio",
        "July": "Julio", "August": "Agosto", "September": "Septiembre",
        "October": "Octubre", "November": "Noviembre", "December": "Diciembre"
    }
    dias = {
        "Monday": "Lunes", "Tuesday": "Martes", "Wednesday": "Miércoles",
        "Thursday": "Jueves", "Friday": "Viernes", "Saturday": "Sábado",
        "Sunday": "Domingo"
    }
    
    # Generar la fecha en inglés y reemplazar
    english_date_str = dt.strftime('%A, %d de %B')
    for eng, esp in meses.items(): english_date_str = english_date_str.replace(eng, esp)
    for eng, esp in dias.items(): english_date_str = english_date_str.replace(eng, esp)
    return english_date_str

def create_app():
    app = Flask(__name__)

    
    # IMPORTANTE: Necesario para sesiones y seguridad
    app.secret_key = 'super_secret_key_cambiar_en_produccion' 
    
  # Registrar el filtro personalizado para que esté disponible en todas las plantillas
    app.jinja_env.filters['format_date_es'] = format_date_es
    
    init_db(app)

    from routes.main import main_bp
    app.register_blueprint(main_bp)

    return app

if __name__ == "__main__":
    app = create_app()
    app.run(debug=True)