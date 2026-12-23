@echo off
rem 答辩/试用部署（校园网低姿态模式）
rem 合规要点：
rem  1. 防火墙仅对校内网段开放（校外不可达），首次使用请以管理员身份运行
rem     一次放行命令（见 docs/部署方案.md 或本文件末尾注释）
rem  2. 仅在演示/试用时段运行，用完即关（关掉本窗口即停止服务）
rem  3. 应用自带限流（20 次/分/IP），请勿更改防火墙为全网开放
cd /d %~dp0..\backend
if not exist .venv python -m venv .venv
call .venv\Scripts\activate.bat
pip install -q -r requirements.txt
echo.
echo ============================================================
echo  ClauseGuard 已启动（校园网低姿态模式）
echo  本机访问：     http://localhost:8000
echo  校内网访问：   http://59.66.17.110:8000 （仅校内网段可达）
echo  停止：关掉本窗口或按 Ctrl+C
echo  注意：演示期间请勿让电脑休眠；用完请关闭本窗口
echo ============================================================
rem 首次放行防火墙（管理员 PowerShell 运行一次）：
rem   netsh advfirewall firewall add rule name="ClauseGuard-campus-only" dir=in action=allow protocol=TCP localport=8000 remoteip=59.66.0.0/16,166.111.0.0/16,101.5.0.0/16,101.6.0.0/16,183.172.0.0/16,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16
uvicorn app.main:app --host 0.0.0.0 --port 8000
