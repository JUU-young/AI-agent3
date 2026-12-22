@echo off
rem 윈도우에서 설치 파일 만들기 (한 번에): 이 파일을 더블클릭하거나 명령 창에서 실행
rem 필요: Python 3.11 이상, Inno Setup 6 (https://jrsoftware.org/isinfo.php)
chcp 65001 >nul
cd /d "%~dp0.."
python -m venv .build-venv || goto :error
call .build-venv\Scripts\activate.bat
pip install -r requirements.txt -r packaging\requirements-build.txt || goto :error
pyinstaller packaging\ActivityRecord.spec --noconfirm --distpath dist --workpath build || goto :error
set ISCC="%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not exist %ISCC% set ISCC="%ProgramFiles%\Inno Setup 6\ISCC.exe"
%ISCC% packaging\installer.iss || goto :error
echo.
echo 완료: dist 폴더에 활동기록-설치-*.exe 가 생겼습니다.
pause
exit /b 0
:error
echo 실패했습니다. 위의 오류 메시지를 확인하세요.
pause
exit /b 1
