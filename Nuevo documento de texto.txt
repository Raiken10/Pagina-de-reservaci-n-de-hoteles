instalar las cosas

local para entrar a la pagina

http://localhost:5000/

1. Abre una terminal
Abre una línea de comandos en tu sistema. Puedes usar Command Prompt (CMD) o PowerShell en Windows.

2. Navega a la carpeta de tu proyecto
Usa el comando cd para moverte al directorio de tu proyecto.

bash
cd C:\xampp\htdocs\travel_planner_complete
3. Activa el entorno virtual
Una vez en la carpeta del proyecto, ejecuta el siguiente comando para activar el entorno virtual que ya existe.

bash
.\venv\Scripts\activate
Después de ejecutarlo, verás que al inicio de la línea de comandos aparece (venv). Esto indica que el entorno virtual está activo.

4. Instala los requisitos
Ahora que estás en el entorno virtual, ejecuta el siguiente comando. pip leerá el archivo requirements.txt e instalará todas las librerías especificadas.

bash
pip install -r requirements.txt
El comando comenzará a descargar e instalar cada una de las dependencias. Una vez que termine, ¡tendrás todo lo necesario para ejecutar tu proyecto!