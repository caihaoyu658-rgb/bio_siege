@echo off
chcp 65001 >nul
rem 一键启动：缺什么补什么（依赖、素材、网页打包），然后启动服务端。
rem 后面可以跟服务端参数，例如：start.bat --port 8000 --bots 12
setlocal
cd /d "%~dp0.."

where python >nul 2>nul
if errorlevel 1 (
  echo [错误] 没找到 Python，请先安装 Python 3.10 或更高版本
  pause
  exit /b 1
)
python -c "import aiohttp" 2>nul
if errorlevel 1 (
  echo [准备] 安装服务端依赖 aiohttp ...
  python -m pip install aiohttp
  if errorlevel 1 goto :fail
)
if not exist "client\public\assets\models\human_swat.glb" (
  echo [准备] 下载模型和贴图，大约 30MB ...
  python tools\fetch_assets.py
  if errorlevel 1 goto :fail
  if exist "client\dist" rmdir /s /q "client\dist"
)
if not exist "client\dist\index.html" (
  where npm >nul 2>nul
  if errorlevel 1 (
    echo [错误] 没找到 Node.js，请先安装 Node.js 20 或更高版本
    pause
    exit /b 1
  )
  echo [准备] 正在打包网页客户端，第一次会久一点 ...
  pushd client
  if not exist node_modules call npm install
  call npm run build
  if errorlevel 1 (
    popd
    goto :fail
  )
  popd
)

echo.
echo   服务端启动后，用浏览器打开下面打印出来的地址就能玩。关掉这个窗口就是关服。
echo.
python server\main.py %*
pause
exit /b 0

:fail
echo.
echo [错误] 上面这一步失败了，请看报错信息
pause
exit /b 1
