<#
.SYNOPSIS
    Manage SAISH's project-owned local MySQL 8 instance (port 3307).

.DESCRIPTION
    SAISH stores everything in MySQL 8. For development this script runs a
    throwaway MySQL server that belongs to the project: its data directory
    lives in .\data\mysql (already git-ignored), it listens on 127.0.0.1:3307
    only, and it does not touch any system MySQL service on port 3306.

    It creates the databases `saish` and `saish_test` plus the app user
    `saish` / `saish_dev_password`, which matches the default DATABASE_URL:

        mysql+aiomysql://saish:saish_dev_password@127.0.0.1:3307/saish?charset=utf8mb4

    You do NOT need this script if you already have your own MySQL 8 server —
    just create a database and point DATABASE_URL at it.

.EXAMPLE
    .\scripts\mysql_dev.ps1 init      # first time: initialise, start, create db + user
    .\scripts\mysql_dev.ps1 start
    .\scripts\mysql_dev.ps1 status
    .\scripts\mysql_dev.ps1 stop
    .\scripts\mysql_dev.ps1 reset     # wipe the local instance's data dir (destructive!)
#>
param(
    [Parameter(Position = 0)]
    [ValidateSet('init', 'start', 'stop', 'restart', 'status', 'reset')]
    [string]$Action = 'status',

    # Optional: override where the MySQL 8 binaries (mysqld.exe, mysql.exe) live.
    [string]$MySqlHome = ''
)

$ErrorActionPreference = 'Stop'

$Root = Split-Path -Parent $PSScriptRoot
$DataDir = Join-Path $Root 'data\mysql'
$Ini = Join-Path $DataDir 'my.ini'
$Port = 3307
$AppDb = 'saish'
$TestDb = 'saish_test'
$AppUser = 'saish'
$AppPassword = 'saish_dev_password'

function Find-MySqlHome {
    if ($MySqlHome) { return $MySqlHome.TrimEnd('\', '/') }
    $candidates = @(
        'C:\Program Files\MySQL\MySQL Server 8.0',
        'C:\Program Files\MySQL\MySQL Server 8.4',
        'C:\Program Files\MySQL\MySQL Server 8.1',
        'C:\Program Files\MySQL\MySQL Server 8.2',
        'C:\Program Files\MySQL\MySQL Server 8.3'
    )
    foreach ($c in $candidates) {
        if (Test-Path (Join-Path $c 'bin\mysqld.exe')) { return $c }
    }
    $cmd = Get-Command mysqld.exe -ErrorAction SilentlyContinue
    if ($cmd) { return (Split-Path -Parent (Split-Path -Parent $cmd.Source)) }
    throw "Could not find MySQL 8 (mysqld.exe). Install MySQL Server 8, or pass -MySqlHome 'C:\path\to\mysql'."
}

$MySqlHome = Find-MySqlHome
$Bin = Join-Path $MySqlHome 'bin'
$Mysqld = Join-Path $Bin 'mysqld.exe'
$Mysql = Join-Path $Bin 'mysql.exe'
$Admin = Join-Path $Bin 'mysqladmin.exe'
if (-not (Test-Path $Mysqld)) { throw "mysqld.exe not found in $Bin" }

function Test-Port {
    $conn = Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue
    return [bool]$conn
}

function Test-Ping {
    # While the server is still starting, mysqladmin writes to stderr. Windows
    # PowerShell 5.1 turns native stderr into a terminating error when
    # $ErrorActionPreference is 'Stop', so relax it for this one call.
    $prev = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        & $Admin --protocol=TCP -h 127.0.0.1 -P $Port -u root ping 2>&1 | Out-Null
        return ($LASTEXITCODE -eq 0)
    } finally {
        $ErrorActionPreference = $prev
    }
}

function Wait-Ready {
    param([int]$Seconds = 60)
    $deadline = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $deadline) {
        if (Test-Path $Admin) {
            if (Test-Ping) { return $true }
        } elseif (Test-Port) {
            return $true
        }
        Start-Sleep -Milliseconds 800
    }
    return $false
}

function Write-Ini {
    $base = $MySqlHome -replace '\\', '/'
    $data = $DataDir -replace '\\', '/'
    $lines = @(
        '[mysqld]',
        "basedir=$base",
        "datadir=$data",
        "port=$Port",
        'bind-address=127.0.0.1',
        'mysqlx=0',
        'character-set-server=utf8mb4',
        'collation-server=utf8mb4_unicode_ci',
        "log-error=$data/server.err",
        "pid-file=$data/mysqld.pid"
    )
    Set-Content -Path $Ini -Value $lines -Encoding ASCII
}

function Start-Instance {
    if (Test-Port) {
        Write-Host "MySQL (SAISH) is already listening on 127.0.0.1:$Port."
        return
    }
    if (-not (Test-Path (Join-Path $DataDir 'mysql'))) {
        throw "No data directory found at $DataDir. Run '.\scripts\mysql_dev.ps1 init' first."
    }
    if (-not (Test-Path $Ini)) { Write-Ini }
    Write-Host "Starting MySQL (SAISH) on 127.0.0.1:$Port ..."
    Start-Process -FilePath $Mysqld -ArgumentList "--defaults-file=`"$Ini`"" -WindowStyle Hidden | Out-Null
    if (-not (Wait-Ready)) {
        Write-Host "MySQL did not become ready in time. Last lines of server.err:" -ForegroundColor Red
        $errFile = Join-Path $DataDir 'server.err'
        if (Test-Path $errFile) { Get-Content $errFile -Tail 25 }
        exit 1
    }
    Write-Host "MySQL (SAISH) is up on 127.0.0.1:$Port."
}

function Stop-Instance {
    if (-not (Test-Port)) {
        Write-Host "MySQL (SAISH) is not running."
        return
    }
    if (Test-Path $Admin) {
        $prev = $ErrorActionPreference
        $ErrorActionPreference = 'Continue'
        try {
            & $Admin --protocol=TCP -h 127.0.0.1 -P $Port -u root shutdown 2>&1 | Out-Null
        } finally {
            $ErrorActionPreference = $prev
        }
    }
    $deadline = (Get-Date).AddSeconds(25)
    while ((Get-Date) -lt $deadline -and (Test-Port)) { Start-Sleep -Milliseconds 500 }
    if (Test-Port) {
        $pidFile = Join-Path $DataDir 'mysqld.pid'
        if (Test-Path $pidFile) {
            $serverPid = (Get-Content $pidFile -ErrorAction SilentlyContinue | Select-Object -First 1)
            if ($serverPid) { Stop-Process -Id ([int]$serverPid) -Force -ErrorAction SilentlyContinue }
        }
        Start-Sleep -Milliseconds 800
    }
    if (Test-Port) { Write-Host "Could not stop MySQL on port $Port." -ForegroundColor Red; exit 1 }
    Write-Host "MySQL (SAISH) stopped."
}

function Initialize-Instance {
    New-Item -ItemType Directory -Force -Path $DataDir | Out-Null
    $systemDb = Join-Path $DataDir 'mysql'
    if (-not (Test-Path $systemDb)) {
        Write-Host "Initialising a fresh MySQL data directory in $DataDir ..."
        # --initialize insists on an empty directory, so keep my.ini out of the way.
        $hadIni = Test-Path $Ini
        if ($hadIni) { Move-Item -Force $Ini (Join-Path $env:TEMP 'saish-my.ini.tmp') }
        try {
            & $Mysqld --no-defaults --initialize-insecure "--basedir=$MySqlHome" "--datadir=$DataDir" --console
            if ($LASTEXITCODE -ne 0) { throw "mysqld --initialize-insecure failed (exit $LASTEXITCODE)." }
        } finally {
            if ($hadIni) { Move-Item -Force (Join-Path $env:TEMP 'saish-my.ini.tmp') $Ini }
        }
    } else {
        Write-Host "Existing data directory found — keeping it."
    }
    if (-not (Test-Path $Ini)) { Write-Ini }
}

function Initialize-Databases {
    $sql = @"
CREATE DATABASE IF NOT EXISTS ``$AppDb`` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE DATABASE IF NOT EXISTS ``$TestDb`` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER IF NOT EXISTS '$AppUser'@'127.0.0.1' IDENTIFIED WITH mysql_native_password BY '$AppPassword';
CREATE USER IF NOT EXISTS '$AppUser'@'localhost' IDENTIFIED WITH mysql_native_password BY '$AppPassword';
ALTER USER '$AppUser'@'127.0.0.1' IDENTIFIED WITH mysql_native_password BY '$AppPassword';
ALTER USER '$AppUser'@'localhost' IDENTIFIED WITH mysql_native_password BY '$AppPassword';
GRANT ALL PRIVILEGES ON ``$AppDb``.* TO '$AppUser'@'127.0.0.1';
GRANT ALL PRIVILEGES ON ``$TestDb``.* TO '$AppUser'@'127.0.0.1';
GRANT ALL PRIVILEGES ON ``$AppDb``.* TO '$AppUser'@'localhost';
GRANT ALL PRIVILEGES ON ``$TestDb``.* TO '$AppUser'@'localhost';
FLUSH PRIVILEGES;
"@
    $sql | & $Mysql --protocol=TCP -h 127.0.0.1 -P $Port -u root --default-character-set=utf8mb4 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) {
        $sql | & $Mysql --protocol=TCP -h 127.0.0.1 -P $Port -u root --default-character-set=utf8mb4
        throw "Could not create the databases / app user."
    }
    Write-Host "Databases '$AppDb' and '$TestDb' and user '$AppUser' are ready."
}

switch ($Action) {
    'init' {
        Initialize-Instance
        Start-Instance
        Initialize-Databases
        & $Mysql --protocol=TCP -h 127.0.0.1 -P $Port -u $AppUser "-p$AppPassword" -e "SELECT VERSION() AS mysql_version, CURRENT_USER() AS connected_as;" $AppDb
    }
    'start' { Start-Instance }
    'stop' { Stop-Instance }
    'restart' { Stop-Instance; Start-Instance }
    'reset' {
        Stop-Instance
        if (Test-Path $DataDir) {
            Get-ChildItem -Force $DataDir | Remove-Item -Recurse -Force
        }
        Write-Host "Local MySQL data directory wiped. Run '.\scripts\mysql_dev.ps1 init' to start fresh."
    }
    'status' {
        if (-not (Test-Port)) {
            Write-Host "MySQL (SAISH): stopped (nothing is listening on 127.0.0.1:$Port)."
        } else {
            Write-Host "MySQL (SAISH): listening on 127.0.0.1:$Port (data: $DataDir)."
            if (Test-Path $Admin) {
                if (Test-Ping) { Write-Host "Server responds to ping." }
                else { Write-Host "Port is open but the server is not answering pings yet (still starting?)." }
            }
        }
    }
}
