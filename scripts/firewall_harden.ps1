# ============================================================
# ClauseGuard 答辩部署 · 防火墙一键加固（以管理员身份运行）
# 目标：校园网只能访问本机 8000 端口的 ClauseGuard，其余一律不可达
# 用法：右键开始菜单 → 终端(管理员) → powershell -ExecutionPolicy Bypass -File 本文件
# 回滚：见文件末尾注释
# ============================================================

# 0) 自检管理员权限
if (-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Host "请以管理员身份运行本脚本！" -ForegroundColor Red
    exit 1
}

# 1) 删除历史遗留的「Python」程序级放行（放行了 python.exe 所有端口，过于宽）
$pyRules = Get-NetFirewallRule -DisplayName "Python" -ErrorAction SilentlyContinue
if ($pyRules) {
    $pyRules | Remove-NetFirewallRule
    Write-Host "[1/5] 已删除 Python 程序级放行规则（ $($pyRules.Count) 条）——python 进程不再全端口对外" -ForegroundColor Green
} else {
    Write-Host "[1/5] 无 Python 程序级规则，跳过" -ForegroundColor Gray
}

# 2) 管理面端口显式阻断（Block 规则优先于任何 Allow，双保险）
#    SSH 22 / RDP 3389 / SMB 445+139 / RPC 135
foreach ($port in 22, 3389, 445, 139, 135) {
    $name = "Block-In-TCP-$port"
    if (-not (Get-NetFirewallRule -DisplayName $name -ErrorAction SilentlyContinue)) {
        New-NetFirewallRule -DisplayName $name -Direction Inbound -Action Block -Protocol TCP -LocalPort $port | Out-Null
    }
}
Write-Host "[2/5] 已显式阻断入站 22/135/139/445/3389（SSH/RPC/SMB/RDP）" -ForegroundColor Green

# 3) 删除旧的 8000 全网放行（若之前加过），换成仅校内网段的精确放行
Get-NetFirewallRule -DisplayName "ClauseGuard*" -ErrorAction SilentlyContinue | Remove-NetFirewallRule
New-NetFirewallRule -DisplayName "ClauseGuard-campus-only" `
    -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8000 `
    -RemoteAddress 59.66.0.0/16, 166.111.0.0/16, 101.5.0.0/16, 101.6.0.0/16, `
                   183.172.0.0/16, 10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16 | Out-Null
Write-Host "[3/5] 已放行 8000 端口（仅校内网段：59.66/166.111/101.5/101.6/183.172 及内网段）" -ForegroundColor Green

# 4) 确认三个网络配置文件的默认入站策略 = 阻止（默认拒绝的根基）
Set-NetFirewallProfile -DefaultInboundAction Block
Write-Host "[4/5] 已确认所有网络配置文件默认入站策略 = Block（默认全拒）" -ForegroundColor Green

# 5) 确认防火墙本身处于启用状态
Set-NetFirewallProfile -Enabled True
Write-Host "[5/5] 防火墙已启用。加固完成。" -ForegroundColor Green

Write-Host ""
Write-Host "验证方法：手机连校园 WiFi 访问 http://59.66.17.110:8000 应通；" -ForegroundColor Cyan
Write-Host "          同方式访问 59.66.17.110 的 22/3389/445 端口应全部连不上。" -ForegroundColor Cyan
Write-Host ""
Write-Host "回滚（管理员）：Remove-NetFirewallRule -DisplayName 'ClauseGuard-campus-only','Block-In-TCP-*'" -ForegroundColor DarkGray

# 注意：第三方应用自加的放行规则（飞书/微信等）未删除——它们依赖默认策略外的
# 程序级放行，端口各异。若要绝对严格的「仅 8000」，可在防火墙高级设置里
# 手动禁用其余入站 Allow 规则，但可能影响那些软件的局域网功能。
