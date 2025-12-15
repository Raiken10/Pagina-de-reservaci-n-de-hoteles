import mysql.connector

class MySQL:
    def __init__(self):
        self.connection = mysql.connector.connect(
            host='localhost',
            user='root',
            password='',  # Tu contraseña de MySQL
            database='travel_planner_db',
            charset='utf8mb4'
        )

mysql = MySQL()

def init_db(app):
    # No necesita configuración adicional ya que la conexión se hace directamente
    pass
