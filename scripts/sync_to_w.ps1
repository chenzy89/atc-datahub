<#
  本机 (E:\atc_datahub) -> W 盘同步交付包生成脚本
  ------------------------------------------------------------
  默认只列出本机与 W 盘的源码/配置/文档差异（dry-run，不写盘）。
  加 -Apply 后生成 W:\atc_datahub_sync\<日期>\ 交付包并更新团队日志副本。

  用法：
    powershell -File scripts\sync_to_w.ps1                    # 查看差异
    powershell -File scripts\sync_to_w.ps1 -Apply            # 生成当日交付包
    powershell -File scripts\sync_to_w.ps1 -Apply -Date 2026-11-12

  说明：W:\atc_datahub 对当前 Windows 账号为只读共享，因此只生成交付包，
        最终落位由远程 Linux 主机执行 apply_on_server.sh 完成。
#>
param(
    [switch]$Apply,
    [string]$Date       = (Get-Date -Format 'yyyy-MM-dd'),
    [string]$LocalRoot  = 'E:\atc_datahub',
    [string]$RemoteRoot = 'W:\atc_datahub',
    [string]$SyncRoot   = 'W:\atc_datahub_sync'
)

$ErrorActionPreference = 'Stop'
$Utf8NoBom = New-Object System.Text.UTF8Encoding $false

$exts = @('.py','.json','.md','.toml','.txt','.sh','.ps1','.service','.csv',
          '.html','.js','.css','.yaml','.yml','.cfg','.ini','.sql')
$skipDirs = @('.git','.venv','venv','__pycache__','.pytest_cache','data','logs','gaul',
              'radar_history','airport_tracks','voice','renders','dist','build',
              'node_modules','.sync_backup','atc_datahub_sync','cloud_map')
$skipFiles = @('config.local.json','*.pyc','*.pyo','*.db','*.log','*.gz','*.png','*.jpg',
               '*.xlsx','*.pdf','*.pid','*.db-wal','*.db-shm')

function Get-Candidates([string]$root) {
    $out = @{}
    if (-not (Test-Path -LiteralPath $root)) { return ,$out }
    Get-ChildItem -LiteralPath $root -Recurse -File -Force -ErrorAction SilentlyContinue | ForEach-Object {
        $rel = $_.FullName.Substring($root.Length).TrimStart('\','/').Replace('\','/')
        $parts = $rel.Split('/')
        # 强制同步的交付物：离线 3D 底图成品（prd_*.png / prd_z13_single.jpg）与仓库忽略规则
        $isForced = ($rel -match '^aftn_web/static/geo/prd_.*\.png$') -or
                    ($rel -eq 'aftn_web/static/geo/prd_z13_single.jpg') -or
                    ($rel -eq '.gitignore')
        $skip = $false
        if (-not $isForced) {
            if ($parts.Length -gt 1) {
                foreach ($p in $parts[0..($parts.Length - 2)]) {
                    if ($skipDirs -contains $p) { $skip = $true; break }
                }
            }
            if (-not $skip) {
                foreach ($pat in $skipFiles) {
                    if ($_.Name -like $pat) { $skip = $true; break }
                }
            }
        }
        $ext = [System.IO.Path]::GetExtension($_.Name).ToLower()
        if ($isForced -or (-not $skip -and ($exts -contains $ext))) { $out[$rel] = $_.FullName }
    }
    return ,$out
}

function Get-Sha([string]$path) {
    return (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash
}

Write-Host "本机   : $LocalRoot"
Write-Host "对照   : $RemoteRoot"
Write-Host "交付根 : $SyncRoot"
Write-Host ""

$local  = Get-Candidates $LocalRoot
$remote = Get-Candidates $RemoteRoot

$diffs = @()
foreach ($rel in ($local.Keys | Sort-Object)) {
    $lp = $local[$rel]
    $lh = Get-Sha $lp
    if (-not $remote.ContainsKey($rel)) {
        $diffs += [pscustomobject]@{
            Path = $rel; Kind = '新增'; Size = (Get-Item -LiteralPath $lp -Force).Length; Hash = $lh
        }
    } elseif ((Get-Sha $remote[$rel]) -ne $lh) {
        $diffs += [pscustomobject]@{
            Path = $rel; Kind = '修改'; Size = (Get-Item -LiteralPath $lp -Force).Length; Hash = $lh
        }
    }
}

Write-Host "本机扫描 $($local.Count) 个候选文件，对照 W 盘后发现 $($diffs.Count) 处差异："
if ($diffs.Count -gt 0) {
    $diffs | Select-Object Kind, Path, Size | Format-Table -AutoSize | Out-Host
} else {
    Write-Host "  （无差异，无需同步）"
}

if (-not $Apply) {
    Write-Host ""
    Write-Host "这是 dry-run，未写盘。确认无误后加 -Apply 生成交付包。"
    exit 0
}

# ---------- 生成交付包 ----------
if (-not (Test-Path -LiteralPath $SyncRoot)) {
    New-Item -ItemType Directory -Path $SyncRoot -Force | Out-Null
}
$pkg = Join-Path $SyncRoot $Date
New-Item -ItemType Directory -Path $pkg -Force | Out-Null

foreach ($d in $diffs) {
    $dst = Join-Path $pkg ($d.Path.Replace('/','\'))
    New-Item -ItemType Directory -Path (Split-Path -Path $dst -Parent) -Force | Out-Null
    Copy-Item -LiteralPath $local[$d.Path] -Destination $dst -Force
}

# 团队日志：交付包内一份 + 同步根一份（便于团队直接查阅）
$cl = Join-Path $LocalRoot 'CHANGELOG.md'
if (Test-Path -LiteralPath $cl) {
    Copy-Item -LiteralPath $cl -Destination (Join-Path $pkg 'CHANGELOG.md') -Force
    Copy-Item -LiteralPath $cl -Destination (Join-Path $SyncRoot 'CHANGELOG.md') -Force
}

# 落位脚本：放到交付包根目录，保持 CHANGELOG 中记录的路径一致；统一 LF 换行
$ap = Join-Path $LocalRoot 'scripts\apply_on_server.sh'
if (Test-Path -LiteralPath $ap) {
    $txt = [System.IO.File]::ReadAllText($ap).Replace("`r`n", "`n")
    [System.IO.File]::WriteAllText((Join-Path $pkg 'apply_on_server.sh'), $txt, $Utf8NoBom)
}

# MANIFEST.md：本次交付清单与校验值
$lines = @()
$lines += "# 同步交付包 · $Date"
$lines += ""
$lines += "- 生成时间：$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')"
$lines += "- 来源：$LocalRoot（本机 Windows 开发环境）"
$lines += "- 对照：$RemoteRoot（只读共享）"
$lines += "- 差异文件数：$($diffs.Count)"
$lines += ""
$lines += "| 类型 | 文件（相对项目根） | 大小(B) | SHA256(前16位) |"
$lines += "|---|---|---:|---|"
foreach ($d in $diffs) {
    $lines += "| $($d.Kind) | ``$($d.Path)`` | $($d.Size) | $($d.Hash.Substring(0,16)) |"
}
$lines += ""
$lines += "> 落位：在远程 Linux 主机执行 ``bash /home/share/atc_datahub_sync/$Date/apply_on_server.sh $Date``"
$lines += "> 脚本会先备份原文件到 ```$PROJECT_ROOT/.sync_backup/$Date/``，覆盖后 py_compile 校验，失败自动回滚。"
$lines += "> 覆盖后需重启远端服务才生效。"
[System.IO.File]::WriteAllText((Join-Path $pkg 'MANIFEST.md'),
    ($lines -join "`n") + "`n", $Utf8NoBom)

# 同步根 README：长期规则说明
$readme = @()
$readme += "# ATC 综合数据中心 · 本机改动同步区"
$readme += ""
$readme += "``W:\atc_datahub`` 对 Windows 账号只读，故本机改动以「交付包」形式放在本目录，"
$readme += "由远程 Linux 主机执行落位脚本写入项目目录。"
$readme += ""
$readme += "| 路径 | 内容 |"
$readme += "|---|---|"
$readme += "| ``CHANGELOG.md`` | 团队更新日志（每次改动必更新） |"
$readme += "| ``README.md`` | 本说明 |"
$readme += "| ``<YYYY-MM-DD>\MANIFEST.md`` | 当日变更清单 + SHA256 校验值 |"
$readme += "| ``<YYYY-MM-DD>\apply_on_server.sh`` | 远程主机落位脚本（备份 / 覆盖 / 校验 / 回滚） |"
$readme += "| ``<YYYY-MM-DD>\<相对路径>`` | 与项目目录同构的变更文件 |"
$readme += ""
$readme += "流程：本机执行 ``powershell -File scripts\sync_to_w.ps1 -Apply`` → 更新日志 → "
$readme += "远程主机执行 ``bash /home/share/atc_datahub_sync/<日期>/apply_on_server.sh <日期>`` → 回归 → 提交 Git。"
$readme += ""
$readme += "不同步：运行时数据库 / 雷达历史 / 日志 / ``.venv`` / ``config.local.json`` / PID / 瓦片原始缓存 data/prd_tiles/。"
$readme += "同步：``aftn_web/static/geo/prd_*.png``（离线 3D 底图成品）、``prd_z13_single.jpg``（z13 单张贴图），分块瓦片方案已删除，不再同步。"
[System.IO.File]::WriteAllText((Join-Path $SyncRoot 'README.md'),
    ($readme -join "`n") + "`n", $Utf8NoBom)

Write-Host ""
Write-Host "交付包已生成：$pkg"
Write-Host "  MANIFEST.md / CHANGELOG.md / apply_on_server.sh / $($diffs.Count) 个差异文件"
Write-Host "  同步根日志：$SyncRoot\CHANGELOG.md"
Write-Host ""
Write-Host "下一步：在远程 Linux 主机执行 bash /home/share/atc_datahub_sync/$Date/apply_on_server.sh $Date"
