# ============================================================
# ClauseGuard 部署 · 防火墙配置（以管理员身份运行一次）
# 原则：本次部署只引入一条放行——8000 端口、仅校内网段。
#       其余端口/规则（SSH、远程桌面等你自己的服务）一概不动。
# 用法：右键开始菜单 → 终端(管理员) →
#       powershell -ExecutionPolicy Bypass -File scripts\firewall_harden.ps1
# ============================================================

if (-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Host "请以管理员身份运行本脚本！" -ForegroundColor Red
    exit 1
}

# 1) 删除「Python」程序级放行（uvicorn 首次运行弹窗产生的，放行的是
#    python.exe 的所有端口——不止 8000。删除后换成下面的精确端口规则，
#    本次部署的暴露面就只剩 8000 一条。不影响 python 任何出站使用）
$pyRules = Get-NetFirewallRule -DisplayName "Python" -ErrorAction SilentlyContinue
if ($pyRules) {
    $pyRules | Remove-NetFirewallRule
    Write-Host "[1/3] 已删除 Python 程序级放行（$($pyRules.Count) 条，它是全端口放行，换为精确规则）" -ForegroundColor Green
} else {
    Write-Host "[1/3] 无 Python 程序级规则，跳过" -ForegroundColor Gray
}

# 2) 唯一新增放行：8000 端口，仅校内网段（校外不可达）
Get-NetFirewallRule -DisplayName "ClauseGuard*" -ErrorAction SilentlyContinue | Remove-NetFirewallRule
New-NetFirewallRule -DisplayName "ClauseGuard-campus-only" `
    -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8000 `
    -RemoteAddress 59.66.0.0/16, 166.111.0.0/16, 101.5.0.0/16, 101.6.0.0/16, `
                   183.172.0.0/16, 10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16 | Out-Null
Write-Host "[2/3] 已放行 8000（仅校内网段：59.66/166.111/101.5/101.6/183.172 及内网段）" -ForegroundColor Green

# 3) 确认默认入站策略为 Block（Windows 默认即如此，此处仅确认，不改动你现有的任何规则）
$profiles = Get-NetFirewallProfile | Select-Object Name, DefaultInboundAction, Enabled
$profiles | Format-Table
Write-Host "[3/3] 以上应为 Enabled=True 且 DefaultInboundAction=Block（默认全拒）。若是，则本机入站面 = 你原有的规则 + 8000。" -ForegroundColor Green

Write-Host ""
Write-Host "验证：手机连校园 WiFi → http://59.66.17.110:8000 应通。" -ForegroundColor Cyan
Write-Host "回滚：Remove-NetFirewallRule -DisplayName 'ClauseGuard-campus-only'" -ForegroundColor DarkGray
