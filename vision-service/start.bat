@echo off
echo Starting AI Vision Service (YOLOv8 + FastAPI)...
echo.
echo NOTE: The first run will download yolov8n.pt (~6MB) from the internet.
echo       Subsequent runs will use the cached model in vision-service/models/
echo.
call "%~dp0venv\Scripts\activate.bat"
python "%~dp0app.py"
pause
