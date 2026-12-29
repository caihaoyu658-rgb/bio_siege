@echo off
chcp 65001 >nul
rem 改了 client 下面的代码之后，运行它重新打包网页。打包完刷新浏览器就生效，不用重启服务端。
setlocal
cd /d "%~dp0..\client"
if not exist node_modules call npm install
call npm run build
if errorlevel 1 (
  echo [错误] 打包失败，请看上面的报错
  pause
  exit /b 1
)
echo [完成] 刷新浏览器即可
