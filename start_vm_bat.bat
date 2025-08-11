@echo off
cd /d %~dp0

REM VM 환경변수 설정 (각 VM마다 수정 필요)
set VM_ID=VM001
set VM_IP=124.5.163.94
set PORT=64090

echo Starting VM Server %VM_ID% on port %PORT%...
python vm_server.py
