param(
    [switch]$ApplyOnly,
    [switch]$PullDownloads,
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"

$ScriptDir  = Split-Path -Parent $MyInvocation.MyCommand.Path
$ConfigPath = Join-Path $ScriptDir "config.json"
$Iso8859_6  = [System.Text.Encoding]::GetEncoding(28596)
$Utf8       = [System.Text.Encoding]::UTF8

function Load-Config {
    if (-not (Test-Path -LiteralPath $ConfigPath)) {
        throw "ملف الإعدادات غير موجود: $ConfigPath"
    }
    $raw = [IO.File]::ReadAllText($ConfigPath, $Utf8)
    return ($raw | ConvertFrom-Json)
}

function Save-Config($cfg) {
    $json = $cfg | ConvertTo-Json -Depth 6
    [IO.File]::WriteAllText($ConfigPath, $json, $Utf8)
}

function Get-DownloadsDir($cfg) {
    if ($cfg.downloads_dir -and (Test-Path -LiteralPath $cfg.downloads_dir)) {
        return $cfg.downloads_dir
    }
    $defaultDl = Join-Path $env:USERPROFILE "Downloads"
    if (Test-Path -LiteralPath $defaultDl) { return $defaultDl }
    return $env:USERPROFILE
}

function Find-SignatureRecord([byte[]]$data, [byte]$b0, [byte]$b1) {
    for ($i = 0; $i -lt $data.Length - 6; $i++) {
        if ($data[$i] -eq $b0 -and $data[$i + 1] -eq $b1 -and $data[$i + 2] -eq 0x46 -and $data[$i + 3] -eq 0x00) {
            return $i
        }
    }
    return -1
}

function Find-NameSlot([byte[]]$data, [int]$recStart, [int]$maxScan) {
    $limit = [Math]::Min($data.Length - 42, $recStart + $maxScan)
    for ($i = $recStart + 30; $i -le $limit; $i++) {
        if ($data[$i] -eq 0x01 -and ($data[$i + 1] -eq 0x01 -or $data[$i + 1] -eq 0x02) -and $data[$i + 2] -eq 0x02) {
            return ($i + 3)
        }
    }
    return -1
}

function Get-BinFileDate([byte[]]$data) {
    $idx63 = Find-SignatureRecord $data 0x63 0x1B
    $idx64 = Find-SignatureRecord $data 0x64 0x1B
    $idx65 = Find-SignatureRecord $data 0x65 0x1B
    if ($idx63 -lt 0 -or $idx64 -lt 0 -or $idx65 -lt 0) { return $null }
    $recLen = $idx64 - $idx63
    $n63 = Find-NameSlot $data $idx63 ([Math]::Min(64, $recLen))
    if ($n63 -lt 0) { return $null }
    $pfxRel = ($n63 - 1) - $idx63
    $dStart = $idx65 + $pfxRel + 1
    $dEnd = $dStart
    while ($dEnd -lt ($dStart + 40) -and $dEnd -lt $data.Length -and $data[$dEnd] -ne 0) { $dEnd++ }
    if ($dEnd -le $dStart) { return $null }
    return $Iso8859_6.GetString($data[$dStart..($dEnd - 1)]).Trim()
}

function Get-ShortTag($target) {
    if ($target.file_name -match 'V2') { return "VanillaV2" }
    if ($target.file_name -match 'V1') { return "VanillaV1" }
    return "DK"
}

function Get-FileSha256([string]$path) {
    if (-not (Test-Path -LiteralPath $path)) { return "" }
    $sha = [System.Security.Cryptography.SHA256]::Create()
    $fs = [IO.File]::OpenRead($path)
    try {
        return ([BitConverter]::ToString($sha.ComputeHash($fs))).Replace("-", "")
    } finally {
        $fs.Dispose()
        $sha.Dispose()
    }
}

# --- MasrawySat Authenticated Direct Download Helpers (DPAPI-encrypted local storage) ---
function Get-CredFilePath {
    $dir = Join-Path $env:APPDATA "AbouAmmarTool"
    if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }
    return (Join-Path $dir "ms_cred.dat")
}

function Save-MsCredentials([string]$username, [string]$plainPassword) {
    $sec = ConvertTo-SecureString -String $plainPassword -AsPlainText -Force
    $enc = ConvertFrom-SecureString -SecureString $sec
    $obj = @{ user = $username; pass = $enc } | ConvertTo-Json
    [IO.File]::WriteAllText((Get-CredFilePath), $obj, $Utf8)
}

function Load-MsCredentials {
    $p = Get-CredFilePath
    if (-not (Test-Path -LiteralPath $p)) { return $null }
    try {
        $obj = ([IO.File]::ReadAllText($p, $Utf8)) | ConvertFrom-Json
        if (-not $obj.user -or -not $obj.pass) { return $null }
        $sec = ConvertTo-SecureString -String $obj.pass
        $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec)
        try {
            $plain = [Runtime.InteropServices.Marshal]::PtrToStringAuto($bstr)
        } finally {
            [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
        }
        return @{ user = [string]$obj.user; pass = $plain }
    } catch {
        return $null
    }
}

function Clear-MsCredentials {
    $p = Get-CredFilePath
    if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Force }
}

function Get-Md5Hex([string]$text) {
    $md5 = [System.Security.Cryptography.MD5]::Create()
    try {
        $bytes = [System.Text.Encoding]::UTF8.GetBytes($text)
        return ([BitConverter]::ToString($md5.ComputeHash($bytes))).Replace("-", "").ToLowerInvariant()
    } finally {
        $md5.Dispose()
    }
}

function Invoke-MsLogin([string]$username, [string]$plainPassword) {
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $sess = New-Object Microsoft.PowerShell.Commands.WebRequestSession
    $md5Hex = Get-Md5Hex $plainPassword
    $body = @{
        vb_login_username        = $username
        vb_login_password        = ""
        vb_login_md5password     = $md5Hex
        vb_login_md5password_utf = $md5Hex
        cookieuser               = "1"
        do                       = "login"
        securitytoken            = "guest"
        s                        = ""
        url                      = "https://masrawysat.com/"
    }
    $r = Invoke-WebRequest -Uri "https://masrawysat.com/vb/login.php?do=login" -Method Post -Body $body -WebSession $sess -UseBasicParsing -TimeoutSec 25
    $html = [string]$r.Content
    if ($html -match 'خاطئ|غير صحيح|invalid|wrong|you have entered an invalid') {
        throw "فشل تسجيل الدخول: اسم المستخدم أو كلمة المرور غير صحيحة."
    }
    return $sess
}

function Download-MsFile($session, $target, [string]$backupDir) {
    $url = $target.url
    $page = Invoke-WebRequest -Uri $url -WebSession $session -UseBasicParsing -TimeoutSec 25
    $html = [string]$page.Content
    if ($html -match '<title>\s*تسجيل الدخول') {
        throw "انتهت الجلسة أو لم يتم تسجيل الدخول على مصراوي سات."
    }
    $csrf = ""
    if ($html -match 'name="csrf"\s+value="([^"]*)"') { $csrf = $Matches[1] }

    $form = @{
        do       = "dl"
        csrf     = $csrf
        lang     = "ar"
        ns       = "kash"
        ord      = "def"
        base     = "0"
        ms       = "n"
        cat_ids  = ""
        del_cats = ""
    }

    $tmpPath = Join-Path $env:TEMP ("ms_dl_" + [Guid]::NewGuid().ToString("N") + ".bin")
    try {
        $null = Invoke-WebRequest -Uri $url -Method Post -Body $form -WebSession $session -OutFile $tmpPath -UseBasicParsing -TimeoutSec 45
        $bytes = [IO.File]::ReadAllBytes($tmpPath)
        if ($bytes.Length -lt 1024) {
            throw "الملف المحمّل صغير جداً ($($bytes.Length) بايت)."
        }
        $magic = [System.Text.Encoding]::ASCII.GetString($bytes, 0, 5)
        if ($magic -ne "db15S") {
            $peek = [System.Text.Encoding]::UTF8.GetString($bytes, 0, [Math]::Min(200, $bytes.Length))
            if ($peek -match 'تسجيل الدخول|login') {
                throw "الموقع طلب تسجيل الدخول عند التحميل (تحقق من العضوية أو بيانات الحساب)."
            }
            throw "الملف المحمّل ليس بصيغة db15S (تأكد من إعدادات التحميل على الموقع)."
        }

        if (-not (Test-Path -LiteralPath $target.folder)) {
            New-Item -ItemType Directory -Path $target.folder -Force | Out-Null
        }
        $dest = Join-Path $target.folder $target.file_name
        if (Test-Path -LiteralPath $dest) {
            if (-not (Test-Path -LiteralPath $backupDir)) {
                New-Item -ItemType Directory -Path $backupDir -Force | Out-Null
            }
            $stamp = (Get-Date).ToString("yyyyMMdd_HHmmss")
            $bakName = "$([IO.Path]::GetFileNameWithoutExtension($dest))_old_$stamp.bin"
            Copy-Item -LiteralPath $dest -Destination (Join-Path $backupDir $bakName) -Force
        }
        Copy-Item -LiteralPath $tmpPath -Destination $dest -Force
        return "تم التحميل المباشر: $($target.name) ($([Math]::Round($bytes.Length / 1024, 1)) KB)"
    } finally {
        if (Test-Path -LiteralPath $tmpPath) { Remove-Item -LiteralPath $tmpPath -Force -ErrorAction SilentlyContinue }
    }
}

function Patch-BinSignature {
    param(
        [string]$FilePath,
        [string]$BackupDir,
        [string]$Line1,
        [string]$Line2,
        [string]$Line3,
        [string]$Line4,
        [bool]$DryRunMode
    )

    if (-not (Test-Path -LiteralPath $FilePath)) {
        return "تخطّي: الملف غير موجود -> $FilePath"
    }

    $data = [IO.File]::ReadAllBytes($FilePath)
    if ($data.Length -lt 64) {
        return "خطأ: حجم الملف صغير جداً -> $([IO.Path]::GetFileName($FilePath))"
    }

    $magic = [System.Text.Encoding]::ASCII.GetString($data, 0, 5)
    if ($magic -ne "db15S") {
        return "خطأ: هيدر غير مدعوم ($magic) في $([IO.Path]::GetFileName($FilePath))"
    }

    $idx61 = Find-SignatureRecord $data 0x61 0x1B
    $idx62 = Find-SignatureRecord $data 0x62 0x1B
    $idx63 = Find-SignatureRecord $data 0x63 0x1B
    $idx64 = Find-SignatureRecord $data 0x64 0x1B
    $idx65 = Find-SignatureRecord $data 0x65 0x1B

    if ($idx63 -lt 0 -or $idx64 -lt 0 -or $idx61 -lt 0 -or $idx62 -lt 0) {
        return "تحذير: لم يتم العثور على جميع سجلات البصمة (0x1B61..0x1B64) في $([IO.Path]::GetFileName($FilePath))"
    }

    $slotLen = 41
    $recLen = $idx64 - $idx63
    $n63 = Find-NameSlot $data $idx63 ([Math]::Min(64, $recLen))
    if ($n63 -lt 0) {
        return "خطأ: لم يتم العثور على بداية اسم القناة (0x02) في $([IO.Path]::GetFileName($FilePath))"
    }
    $pfxRel = ($n63 - 1) - $idx63

    $bLines = @(
        $Iso8859_6.GetBytes($Line1),
        $Iso8859_6.GetBytes($Line2),
        $Iso8859_6.GetBytes($Line3),
        $Iso8859_6.GetBytes($Line4)
    )
    foreach ($bl in $bLines) {
        if ($bl.Length -gt ($slotLen - 1)) {
            return "خطأ: أحد السطور أطول من 40 حرفاً!"
        }
    }

    if (-not $DryRunMode) {
        if (-not (Test-Path -LiteralPath $BackupDir)) {
            New-Item -ItemType Directory -Path $BackupDir -Force | Out-Null
        }
        $stamp = (Get-Date).ToString("yyyyMMdd_HHmmss")
        $bakName = "$([IO.Path]::GetFileNameWithoutExtension($FilePath))_$stamp.bin"
        Copy-Item -LiteralPath $FilePath -Destination (Join-Path $BackupDir $bakName) -Force
    }

    $origLen = $data.Length
    $indices = @($idx61, $idx62, $idx63, $idx64)
    for ($m = 0; $m -lt 4; $m++) {
        $pfxPos = $indices[$m] + $pfxRel
        $txtPos = $pfxPos + 1
        $data[$pfxPos] = 0x02
        for ($k = 0; $k -lt $slotLen; $k++) { $data[$txtPos + $k] = 0 }
        [Array]::Copy($bLines[$m], 0, $data, $txtPos, $bLines[$m].Length)
    }

    $fileDate = "غير موجود"
    if ($idx65 -ge 0) {
        $dStart = $idx65 + $pfxRel + 1
        $dEnd = $dStart
        while ($dEnd -lt ($dStart + $slotLen) -and $data[$dEnd] -ne 0) { $dEnd++ }
        if ($dEnd -gt $dStart) {
            $fileDate = $Iso8859_6.GetString($data[$dStart..($dEnd - 1)])
        }
    }

    $checkStr = $Iso8859_6.GetString($data)
    $oldHits = ([regex]::Matches($checkStr, "masrawysat|مصراو", [System.Text.RegularExpressions.RegexOptions]::IgnoreCase)).Count

    if (-not $DryRunMode) {
        [IO.File]::WriteAllBytes($FilePath, $data)
    }

    $modeTag = if ($DryRunMode) { "[تجربة] " } else { "" }
    return "$($modeTag)تم: $([IO.Path]::GetFileName($FilePath)) | الحجم=$($data.Length)/$origLen | بقايا مصراوي=$oldHits | تاريخ الملف='$fileDate'"
}

function Pull-FromDownloads($cfg, [string]$dlDir) {
    $logs = @()
    if (-not (Test-Path -LiteralPath $dlDir)) {
        return @("خطأ: فولدر التحميلات غير موجود: $dlDir")
    }

    $backupDir = $cfg.backup_dir
    foreach ($t in $cfg.targets) {
        $match = Get-ChildItem -LiteralPath $dlDir -File -Filter $t.match_pattern -ErrorAction SilentlyContinue |
                 Sort-Object LastWriteTime -Descending |
                 Select-Object -First 1
        if ($null -eq $match) {
            $logs += "لم يُعثر في التحميلات على ملف يطابق ($($t.match_pattern)) لـ [$($t.name)]"
            continue
        }

        if (-not (Test-Path -LiteralPath $t.folder)) {
            New-Item -ItemType Directory -Path $t.folder -Force | Out-Null
        }
        $dest = Join-Path $t.folder $t.file_name

        if (Test-Path -LiteralPath $dest) {
            $hOld = Get-FileSha256 $dest
            $hNew = Get-FileSha256 $match.FullName
            if ($hOld -eq $hNew) {
                $logs += "ملاحظة: [$($t.name)] الملف الموجود في التحميلات مطابق تماماً للملف الحالي."
            }
            if (-not (Test-Path -LiteralPath $backupDir)) {
                New-Item -ItemType Directory -Path $backupDir -Force | Out-Null
            }
            $stamp = (Get-Date).ToString("yyyyMMdd_HHmmss")
            $bakName = "$([IO.Path]::GetFileNameWithoutExtension($dest))_old_$stamp.bin"
            Copy-Item -LiteralPath $dest -Destination (Join-Path $backupDir $bakName) -Force
        }

        Copy-Item -LiteralPath $match.FullName -Destination $dest -Force
        $logs += "تم استيراد: $($match.Name) -> $($t.name) ($($match.LastWriteTime.ToString('yyyy-MM-dd HH:mm')))"
    }
    return $logs
}

function Get-FileStatusInfo($target) {
    $fp = Join-Path $target.folder $target.file_name
    if (-not (Test-Path -LiteralPath $fp)) {
        return @{ State = "missing"; Info = "غير موجود"; DateText = "--/--/----"; AgeDays = -1 }
    }
    $item = Get-Item -LiteralPath $fp
    $kb = [Math]::Round($item.Length / 1024, 1)
    $bytes = [IO.File]::ReadAllBytes($fp)
    $fileDate = Get-BinFileDate $bytes
    $ageDays = ([DateTime]::Now - $item.LastWriteTime).TotalDays

    if ($fileDate -and $fileDate -match '^\d{1,2}/\d{1,2}/\d{4}$') {
        try {
            $dt = [DateTime]::ParseExact($fileDate, "dd/MM/yyyy", [System.Globalization.CultureInfo]::InvariantCulture)
            $ageDays = ([DateTime]::Now - $dt).TotalDays
        } catch { }
    }

    $state = if ($ageDays -ge 30) { "stale" } else { "ok" }
    $ageLabel = if ($ageDays -ge 30) { "  ⚠ يحتاج تحديث" } else { "" }
    $dtShow = if ($fileDate) { $fileDate } else { $item.LastWriteTime.ToString("dd/MM/yyyy") }
    return @{
        State    = $state
        Info     = "$kb KB  •  تاريخ: $dtShow$ageLabel"
        DateText = $dtShow
        AgeDays  = [int][Math]::Floor($ageDays)
    }
}

# --- CLI / Headless mode ---
$cfg = Load-Config
if ($PullDownloads -or $ApplyOnly) {
    if ($PullDownloads) {
        $dl = Get-DownloadsDir $cfg
        Pull-FromDownloads $cfg $dl | ForEach-Object { Write-Output $_ }
    }
    if ($ApplyOnly) {
        foreach ($t in $cfg.targets) {
            $fp = Join-Path $t.folder $t.file_name
            $res = Patch-BinSignature -FilePath $fp -BackupDir $cfg.backup_dir -Line1 $cfg.line1 -Line2 $cfg.line2 -Line3 $cfg.line3 -Line4 $cfg.line4 -DryRunMode ([bool]$DryRun)
            Write-Output $res
        }
    }
    exit 0
}

# --- Modern Dark Navy + Gold WPF GUI (Arabic RTL) ---
Add-Type -AssemblyName PresentationFramework
Add-Type -AssemblyName PresentationCore
Add-Type -AssemblyName WindowsBase
Add-Type -AssemblyName System.Windows.Forms

[xml]$xaml = @"
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        Title="مركز ساتلايت أبو عمار — أداة تحديث وبصمة ملفات القنوات"
        Width="920" Height="860" MinWidth="860" MinHeight="790"
        WindowStartupLocation="CenterScreen"
        FlowDirection="RightToLeft"
        Background="#0B1A30"
        Foreground="#F1F5F9"
        FontFamily="Segoe UI">

  <Window.Resources>
    <Style x:Key="ModernInput" TargetType="TextBox">
      <Setter Property="Background" Value="#0D1E36"/>
      <Setter Property="Foreground" Value="#F8FAFC"/>
      <Setter Property="BorderBrush" Value="#2A4A73"/>
      <Setter Property="BorderThickness" Value="1"/>
      <Setter Property="Padding" Value="10,6"/>
      <Setter Property="FontSize" Value="13"/>
      <Setter Property="VerticalContentAlignment" Value="Center"/>
      <Setter Property="CaretBrush" Value="#F2B830"/>
      <Setter Property="Template">
        <Setter.Value>
          <ControlTemplate TargetType="TextBox">
            <Border x:Name="border" Background="{TemplateBinding Background}"
                    BorderBrush="{TemplateBinding BorderBrush}"
                    BorderThickness="{TemplateBinding BorderThickness}"
                    CornerRadius="8">
              <ScrollViewer x:Name="PART_ContentHost" Margin="2,0"/>
            </Border>
            <ControlTemplate.Triggers>
              <Trigger Property="IsFocused" Value="True">
                <Setter TargetName="border" Property="BorderBrush" Value="#F2B830"/>
              </Trigger>
              <Trigger Property="IsMouseOver" Value="True">
                <Setter TargetName="border" Property="BorderBrush" Value="#4A709E"/>
              </Trigger>
            </ControlTemplate.Triggers>
          </ControlTemplate>
        </Setter.Value>
      </Setter>
    </Style>

    <Style x:Key="PrimaryBtn" TargetType="Button">
      <Setter Property="Foreground" Value="#FFFFFF"/>
      <Setter Property="FontSize" Value="13"/>
      <Setter Property="FontWeight" Value="SemiBold"/>
      <Setter Property="Padding" Value="12,11"/>
      <Setter Property="Cursor" Value="Hand"/>
      <Setter Property="BorderThickness" Value="0"/>
      <Setter Property="Template">
        <Setter.Value>
          <ControlTemplate TargetType="Button">
            <Border x:Name="bd" Background="{TemplateBinding Background}" CornerRadius="10" Padding="{TemplateBinding Padding}">
              <ContentPresenter HorizontalAlignment="Center" VerticalAlignment="Center"/>
            </Border>
            <ControlTemplate.Triggers>
              <Trigger Property="IsMouseOver" Value="True">
                <Setter TargetName="bd" Property="Opacity" Value="0.88"/>
              </Trigger>
              <Trigger Property="IsPressed" Value="True">
                <Setter TargetName="bd" Property="Opacity" Value="0.75"/>
              </Trigger>
            </ControlTemplate.Triggers>
          </ControlTemplate>
        </Setter.Value>
      </Setter>
    </Style>

    <Style x:Key="GhostBtn" TargetType="Button">
      <Setter Property="Background" Value="#163052"/>
      <Setter Property="Foreground" Value="#E2E8F0"/>
      <Setter Property="BorderBrush" Value="#2A4A73"/>
      <Setter Property="BorderThickness" Value="1"/>
      <Setter Property="FontSize" Value="12"/>
      <Setter Property="Padding" Value="10,8"/>
      <Setter Property="Cursor" Value="Hand"/>
      <Setter Property="Template">
        <Setter.Value>
          <ControlTemplate TargetType="Button">
            <Border x:Name="bd" Background="{TemplateBinding Background}"
                    BorderBrush="{TemplateBinding BorderBrush}"
                    BorderThickness="{TemplateBinding BorderThickness}"
                    CornerRadius="8" Padding="{TemplateBinding Padding}">
              <ContentPresenter HorizontalAlignment="Center" VerticalAlignment="Center"/>
            </Border>
            <ControlTemplate.Triggers>
              <Trigger Property="IsMouseOver" Value="True">
                <Setter TargetName="bd" Property="Background" Value="#20436E"/>
                <Setter TargetName="bd" Property="BorderBrush" Value="#F2B830"/>
              </Trigger>
              <Trigger Property="IsPressed" Value="True">
                <Setter TargetName="bd" Property="Background" Value="#0D1E36"/>
              </Trigger>
            </ControlTemplate.Triggers>
          </ControlTemplate>
        </Setter.Value>
      </Setter>
    </Style>
  </Window.Resources>

  <Grid Margin="18">
    <Grid.RowDefinitions>
      <RowDefinition Height="Auto"/>
      <RowDefinition Height="Auto"/>
      <RowDefinition Height="Auto"/>
      <RowDefinition Height="Auto"/>
      <RowDefinition Height="Auto"/>
      <RowDefinition Height="*"/>
      <RowDefinition Height="Auto"/>
    </Grid.RowDefinitions>

    <!-- Animated Brand Header Banner (LeftToRight so logo image is NEVER mirrored!) -->
    <Border x:Name="BannerFrame" Grid.Row="0" CornerRadius="14" Margin="0,0,0,12" Height="175"
            BorderBrush="#E5B23A" BorderThickness="1.5" Background="#1B4374"
            ClipToBounds="True" FlowDirection="LeftToRight">
      <Border.Effect>
        <DropShadowEffect x:Name="BannerGlow" Color="#F2B830" BlurRadius="16" ShadowDepth="0" Opacity="0.28"/>
      </Border.Effect>
      <Grid>
        <!-- Animated Logo/Banner Image (subtle breathing zoom) -->
        <Image x:Name="ImgBanner" Stretch="Uniform" HorizontalAlignment="Center" VerticalAlignment="Center" RenderTransformOrigin="0.5,0.5">
          <Image.RenderTransform>
            <ScaleTransform x:Name="BannerScale" ScaleX="1" ScaleY="1"/>
          </Image.RenderTransform>
        </Image>

        <!-- Sweeping Gold Light Sheen Overlay -->
        <Rectangle IsHitTestVisible="False" Width="180" HorizontalAlignment="Left" Opacity="0.22">
          <Rectangle.Fill>
            <LinearGradientBrush StartPoint="0,0" EndPoint="1,0">
              <GradientStop Color="#00F2B830" Offset="0"/>
              <GradientStop Color="#88FFE7A3" Offset="0.5"/>
              <GradientStop Color="#00F2B830" Offset="1"/>
            </LinearGradientBrush>
          </Rectangle.Fill>
          <Rectangle.RenderTransform>
            <TransformGroup>
              <SkewTransform AngleX="-22"/>
              <TranslateTransform x:Name="SheenTranslate" X="-240"/>
            </TransformGroup>
          </Rectangle.RenderTransform>
        </Rectangle>

        <!-- Live Real-Time Clock Pill -->
        <Border Background="#D90B1A30" BorderBrush="#E5B23A" BorderThickness="1" CornerRadius="18"
                Padding="13,5" HorizontalAlignment="Right" VerticalAlignment="Top" Margin="12,10">
          <StackPanel Orientation="Horizontal" VerticalAlignment="Center">
            <Ellipse x:Name="LiveDot" Width="8" Height="8" Fill="#10B981" Margin="0,0,7,0" VerticalAlignment="Center"/>
            <TextBlock x:Name="TxtLiveClock" Text="00:00:00  •  29/12/2026" FontSize="12" FontWeight="SemiBold"
                       Foreground="#F2B830" FontFamily="Consolas, Segoe UI" VerticalAlignment="Center"/>
          </StackPanel>
        </Border>
      </Grid>
    </Border>

    <!-- Status Cards (3 Files + Monthly Update Alert) -->
    <Grid Grid.Row="1" Margin="0,0,0,12">
      <Grid.ColumnDefinitions>
        <ColumnDefinition Width="*"/>
        <ColumnDefinition Width="10"/>
        <ColumnDefinition Width="*"/>
        <ColumnDefinition Width="10"/>
        <ColumnDefinition Width="*"/>
      </Grid.ColumnDefinitions>

      <Border Grid.Column="0" Background="#112541" BorderBrush="#1E3A5F" BorderThickness="1" CornerRadius="12" Padding="14,10">
        <StackPanel>
          <DockPanel>
            <Ellipse x:Name="Dot0" Width="9" Height="9" Fill="#10B981" VerticalAlignment="Center" Margin="0,0,7,0"/>
            <TextBlock Text="صن بلص داكي (DK)" FontSize="13" FontWeight="SemiBold" Foreground="#F8FAFC"/>
          </DockPanel>
          <TextBlock x:Name="Info0" Text="..." FontSize="11.5" Foreground="#94A3B8" Margin="16,4,0,0"/>
        </StackPanel>
      </Border>

      <Border Grid.Column="2" Background="#112541" BorderBrush="#1E3A5F" BorderThickness="1" CornerRadius="12" Padding="14,10">
        <StackPanel>
          <DockPanel>
            <Ellipse x:Name="Dot1" Width="9" Height="9" Fill="#10B981" VerticalAlignment="Center" Margin="0,0,7,0"/>
            <TextBlock Text="فانيلا V1 (HSP)" FontSize="13" FontWeight="SemiBold" Foreground="#F8FAFC"/>
          </DockPanel>
          <TextBlock x:Name="Info1" Text="..." FontSize="11.5" Foreground="#94A3B8" Margin="16,4,0,0"/>
        </StackPanel>
      </Border>

      <Border Grid.Column="4" Background="#112541" BorderBrush="#1E3A5F" BorderThickness="1" CornerRadius="12" Padding="14,10">
        <StackPanel>
          <DockPanel>
            <Ellipse x:Name="Dot2" Width="9" Height="9" Fill="#10B981" VerticalAlignment="Center" Margin="0,0,7,0"/>
            <TextBlock Text="فانيلا V2 (HSP V2)" FontSize="13" FontWeight="SemiBold" Foreground="#F8FAFC"/>
          </DockPanel>
          <TextBlock x:Name="Info2" Text="..." FontSize="11.5" Foreground="#94A3B8" Margin="16,4,0,0"/>
        </StackPanel>
      </Border>
    </Grid>

    <!-- Signature Card (Inputs + Live Receiver OSD Preview) -->
    <Border Grid.Row="2" Background="#112541" BorderBrush="#1E3A5F" BorderThickness="1" CornerRadius="12" Padding="16,13" Margin="0,0,0,12">
      <Grid>
        <Grid.ColumnDefinitions>
          <ColumnDefinition Width="1.45*"/>
          <ColumnDefinition Width="16"/>
          <ColumnDefinition Width="1*"/>
        </Grid.ColumnDefinitions>

        <!-- Left side: 4 editable signature inputs + date note + downloads dir -->
        <StackPanel Grid.Column="0">
          <TextBlock Text="إعدادات البصمة (5 أسطر)" FontSize="13.5" FontWeight="SemiBold" Foreground="#F2B830" Margin="0,0,0,10"/>
          <Grid>
            <Grid.RowDefinitions>
              <RowDefinition Height="Auto"/>
              <RowDefinition Height="Auto"/>
              <RowDefinition Height="Auto"/>
              <RowDefinition Height="Auto"/>
              <RowDefinition Height="Auto"/>
              <RowDefinition Height="Auto"/>
            </Grid.RowDefinitions>
            <Grid.ColumnDefinitions>
              <ColumnDefinition Width="125"/>
              <ColumnDefinition Width="*"/>
              <ColumnDefinition Width="48"/>
            </Grid.ColumnDefinitions>

            <TextBlock Grid.Row="0" Grid.Column="0" Text="1) السطر الأول:" Foreground="#CBD5E1" FontSize="12.5" VerticalAlignment="Center" Margin="0,0,0,7"/>
            <TextBox Grid.Row="0" Grid.Column="1" x:Name="TxtLine1" Style="{StaticResource ModernInput}" MaxLength="40" Margin="0,0,0,7"/>
            <TextBlock Grid.Row="0" Grid.Column="2" x:Name="Cnt1" Text="0/40" FontSize="11" Foreground="#64748B" VerticalAlignment="Center" HorizontalAlignment="Center" Margin="0,0,0,7"/>

            <TextBlock Grid.Row="1" Grid.Column="0" Text="2) السطر الثاني:" Foreground="#CBD5E1" FontSize="12.5" VerticalAlignment="Center" Margin="0,0,0,7"/>
            <TextBox Grid.Row="1" Grid.Column="1" x:Name="TxtLine2" Style="{StaticResource ModernInput}" MaxLength="40" Margin="0,0,0,7"/>
            <TextBlock Grid.Row="1" Grid.Column="2" x:Name="Cnt2" Text="0/40" FontSize="11" Foreground="#64748B" VerticalAlignment="Center" HorizontalAlignment="Center" Margin="0,0,0,7"/>

            <TextBlock Grid.Row="2" Grid.Column="0" Text="3) السطر الثالث:" Foreground="#CBD5E1" FontSize="12.5" VerticalAlignment="Center" Margin="0,0,0,7"/>
            <TextBox Grid.Row="2" Grid.Column="1" x:Name="TxtLine3" Style="{StaticResource ModernInput}" MaxLength="40" Margin="0,0,0,7"/>
            <TextBlock Grid.Row="2" Grid.Column="2" x:Name="Cnt3" Text="0/40" FontSize="11" Foreground="#64748B" VerticalAlignment="Center" HorizontalAlignment="Center" Margin="0,0,0,7"/>

            <TextBlock Grid.Row="3" Grid.Column="0" Text="4) السطر الرابع:" Foreground="#CBD5E1" FontSize="12.5" VerticalAlignment="Center" Margin="0,0,0,7"/>
            <TextBox Grid.Row="3" Grid.Column="1" x:Name="TxtLine4" Style="{StaticResource ModernInput}" MaxLength="40" Margin="0,0,0,7"/>
            <TextBlock Grid.Row="3" Grid.Column="2" x:Name="Cnt4" Text="0/40" FontSize="11" Foreground="#64748B" VerticalAlignment="Center" HorizontalAlignment="Center" Margin="0,0,0,7"/>

            <TextBlock Grid.Row="4" Grid.Column="0" Text="5) التاريخ:" Foreground="#94A3B8" FontSize="12" VerticalAlignment="Center" Margin="0,0,0,8"/>
            <TextBlock Grid.Row="4" Grid.Column="1" Grid.ColumnSpan="2" Text="تاريخ الملف الأصلي يُترك كما هو (0x1B65)" Foreground="#F2B830" FontSize="11.5" VerticalAlignment="Center" Margin="4,0,0,8"/>

            <TextBlock Grid.Row="5" Grid.Column="0" Text="فولدر التحميلات:" Foreground="#CBD5E1" FontSize="12" VerticalAlignment="Center"/>
            <TextBox Grid.Row="5" Grid.Column="1" x:Name="TxtDl" Style="{StaticResource ModernInput}" FontSize="11.5" FlowDirection="LeftToRight" HorizontalContentAlignment="Left"/>
            <Button Grid.Row="5" Grid.Column="2" x:Name="BtnBrowseDl" Content="..." ToolTip="تغيير فولدر التحميلات" Style="{StaticResource GhostBtn}" Margin="6,0,0,0" Padding="4,6"/>
          </Grid>
        </StackPanel>

        <!-- Right side: Live Receiver OSD Preview -->
        <Border Grid.Column="2" Background="#071222" BorderBrush="#E5B23A" BorderThickness="1" CornerRadius="10" Padding="12,10">
          <StackPanel>
            <DockPanel Margin="0,0,0,8">
              <TextBlock Text="معاينة شكل البصمة على الرسيفر" FontSize="12" FontWeight="SemiBold" Foreground="#F2B830"/>
            </DockPanel>
            <Border Background="#0B2240" CornerRadius="6" Padding="10,6" Margin="0,0,0,5">
              <DockPanel>
                <TextBlock Text="01" Foreground="#64748B" FontSize="11" Width="22" VerticalAlignment="Center"/>
                <TextBlock x:Name="Prev1" Text="" Foreground="#F8FAFC" FontSize="12.5" FontWeight="SemiBold"/>
              </DockPanel>
            </Border>
            <Border Background="#0B2240" CornerRadius="6" Padding="10,6" Margin="0,0,0,5">
              <DockPanel>
                <TextBlock Text="02" Foreground="#64748B" FontSize="11" Width="22" VerticalAlignment="Center"/>
                <TextBlock x:Name="Prev2" Text="" Foreground="#F8FAFC" FontSize="12.5" FontWeight="SemiBold"/>
              </DockPanel>
            </Border>
            <Border Background="#1D4ED8" CornerRadius="6" Padding="10,6" Margin="0,0,0,5">
              <DockPanel>
                <TextBlock Text="03" Foreground="#BFDBFE" FontSize="11" Width="22" VerticalAlignment="Center"/>
                <TextBlock x:Name="Prev3" Text="" Foreground="#FFFFFF" FontSize="12.5" FontWeight="Bold"/>
              </DockPanel>
            </Border>
            <Border Background="#0B2240" CornerRadius="6" Padding="10,6" Margin="0,0,0,5">
              <DockPanel>
                <TextBlock Text="04" Foreground="#64748B" FontSize="11" Width="22" VerticalAlignment="Center"/>
                <TextBlock x:Name="Prev4" Text="" Foreground="#F2B830" FontSize="12.5" FontWeight="SemiBold"/>
              </DockPanel>
            </Border>
            <Border Background="#0B2240" CornerRadius="6" Padding="10,6">
              <DockPanel>
                <TextBlock Text="05" Foreground="#64748B" FontSize="11" Width="22" VerticalAlignment="Center"/>
                <TextBlock x:Name="Prev5" Text="29/12/2026" Foreground="#A7F3D0" FontSize="12.5"/>
              </DockPanel>
            </Border>
          </StackPanel>
        </Border>
      </Grid>
    </Border>

    <!-- Primary Actions -->
    <Grid Grid.Row="3" Margin="0,0,0,10">
      <Grid.ColumnDefinitions>
        <ColumnDefinition Width="*"/>
        <ColumnDefinition Width="9"/>
        <ColumnDefinition Width="1.2*"/>
        <ColumnDefinition Width="9"/>
        <ColumnDefinition Width="*"/>
        <ColumnDefinition Width="9"/>
        <ColumnDefinition Width="*"/>
      </Grid.ColumnDefinitions>

      <Button Grid.Column="0" x:Name="BtnAutoDownload" Content="1) تحميل تلقائي + بصمة" Style="{StaticResource PrimaryBtn}" Background="#059669"/>
      <Button Grid.Column="2" x:Name="BtnPullAndPatch" Content="سحب من التحميلات + بصمة" Style="{StaticResource PrimaryBtn}" Background="#2563EB"/>
      <Button Grid.Column="4" x:Name="BtnPatchOnly" Content="وضع البصمة للحالي" Style="{StaticResource PrimaryBtn}" Background="#D97706"/>
      <Button Grid.Column="6" x:Name="BtnCopyUsb" Content="نسخ للفلاشة USB" Style="{StaticResource PrimaryBtn}" Background="#7C3AED"/>
    </Grid>

    <!-- Secondary Quick Buttons -->
    <Grid Grid.Row="4" Margin="0,0,0,10">
      <Grid.ColumnDefinitions>
        <ColumnDefinition Width="*"/>
        <ColumnDefinition Width="7"/>
        <ColumnDefinition Width="*"/>
        <ColumnDefinition Width="7"/>
        <ColumnDefinition Width="*"/>
        <ColumnDefinition Width="7"/>
        <ColumnDefinition Width="*"/>
        <ColumnDefinition Width="7"/>
        <ColumnDefinition Width="*"/>
        <ColumnDefinition Width="7"/>
        <ColumnDefinition Width="*"/>
        <ColumnDefinition Width="7"/>
        <ColumnDefinition Width="Auto"/>
      </Grid.ColumnDefinitions>

      <Button Grid.Column="0" x:Name="BtnMsAccount" Content="حساب مصراوي" Style="{StaticResource GhostBtn}"/>
      <Button Grid.Column="2" x:Name="BtnOpenLinks" Content="فتح الروابط" Style="{StaticResource GhostBtn}"/>
      <Button Grid.Column="4" x:Name="BtnDkEditor" Content="برنامج داكي" Style="{StaticResource GhostBtn}"/>
      <Button Grid.Column="6" x:Name="BtnHspEditor" Content="برنامج فانيلا" Style="{StaticResource GhostBtn}"/>
      <Button Grid.Column="8" x:Name="BtnRestoreBak" Content="استرجاع نسخة" Style="{StaticResource GhostBtn}"/>
      <Button Grid.Column="10" x:Name="BtnOpenOut" Content="فولدر القنوات" Style="{StaticResource GhostBtn}"/>
      <Button Grid.Column="12" x:Name="BtnClearLog" Content="مسح السجل" Style="{StaticResource GhostBtn}" Padding="12,8"/>
    </Grid>

    <!-- Log Console -->
    <Border Grid.Row="5" Background="#071222" BorderBrush="#1E3A5F" BorderThickness="1" CornerRadius="12" Padding="10">
      <Grid>
        <Grid.RowDefinitions>
          <RowDefinition Height="Auto"/>
          <RowDefinition Height="*"/>
        </Grid.RowDefinitions>
        <TextBlock Grid.Row="0" Text="سجل العمليات" FontSize="11.5" Foreground="#64748B" Margin="4,0,0,5"/>
        <TextBox Grid.Row="1" x:Name="TxtLog" IsReadOnly="True" TextWrapping="Wrap"
                 VerticalScrollBarVisibility="Auto" Background="Transparent" Foreground="#A7F3D0"
                 BorderThickness="0" FontFamily="Consolas, Segoe UI" FontSize="12" Padding="4"/>
      </Grid>
    </Border>

    <!-- Footer -->
    <TextBlock Grid.Row="6" Text="أبو عمار للصيانة والسوفتوير  •  الفرع الرئيسي - نقادة - بجوار البنك الأهلي المصري  •  01094875387 - 01029090106"
               FontSize="11.5" Foreground="#F2B830" Opacity="0.88" HorizontalAlignment="Center" Margin="0,9,0,0"/>
  </Grid>
</Window>
"@

$window = [Windows.Markup.XamlReader]::Load((New-Object System.Xml.XmlNodeReader $xaml))

# Map controls
$ImgBanner       = $window.FindName("ImgBanner")
$BannerScale     = $window.FindName("BannerScale")
$BannerGlow      = $window.FindName("BannerGlow")
$SheenTranslate  = $window.FindName("SheenTranslate")
$LiveDot         = $window.FindName("LiveDot")
$TxtLiveClock    = $window.FindName("TxtLiveClock")
$TxtLine1        = $window.FindName("TxtLine1")
$TxtLine2        = $window.FindName("TxtLine2")
$TxtLine3        = $window.FindName("TxtLine3")
$TxtLine4        = $window.FindName("TxtLine4")
$Cnt1            = $window.FindName("Cnt1")
$Cnt2            = $window.FindName("Cnt2")
$Cnt3            = $window.FindName("Cnt3")
$Cnt4            = $window.FindName("Cnt4")
$Prev1           = $window.FindName("Prev1")
$Prev2           = $window.FindName("Prev2")
$Prev3           = $window.FindName("Prev3")
$Prev4           = $window.FindName("Prev4")
$Prev5           = $window.FindName("Prev5")
$TxtDl           = $window.FindName("TxtDl")
$TxtLog          = $window.FindName("TxtLog")
$BtnBrowseDl     = $window.FindName("BtnBrowseDl")
$BtnAutoDownload = $window.FindName("BtnAutoDownload")
$BtnMsAccount    = $window.FindName("BtnMsAccount")
$BtnOpenLinks    = $window.FindName("BtnOpenLinks")
$BtnPullAndPatch = $window.FindName("BtnPullAndPatch")
$BtnPatchOnly    = $window.FindName("BtnPatchOnly")
$BtnCopyUsb      = $window.FindName("BtnCopyUsb")
$BtnDkEditor     = $window.FindName("BtnDkEditor")
$BtnHspEditor    = $window.FindName("BtnHspEditor")
$BtnRestoreBak   = $window.FindName("BtnRestoreBak")
$BtnOpenOut      = $window.FindName("BtnOpenOut")
$BtnClearLog     = $window.FindName("BtnClearLog")

$Dots  = @($window.FindName("Dot0"),  $window.FindName("Dot1"),  $window.FindName("Dot2"))
$Infos = @($window.FindName("Info0"), $window.FindName("Info1"), $window.FindName("Info2"))

# Load window/taskbar icon safely
$iconPath = Join-Path $ScriptDir "assets\abou_ammar_icon_preview.png"
if (Test-Path -LiteralPath $iconPath) {
    $icoBmp = New-Object System.Windows.Media.Imaging.BitmapImage
    $icoBmp.BeginInit()
    $icoBmp.CacheOption = [System.Windows.Media.Imaging.BitmapCacheOption]::OnLoad
    $icoBmp.UriSource = New-Object System.Uri($iconPath)
    $icoBmp.EndInit()
    $window.Icon = $icoBmp
}

# Load brand banner image safely
$bannerPath = Join-Path $ScriptDir "assets\abou_ammar_header.jpg"
if (Test-Path -LiteralPath $bannerPath) {
    $bmp = New-Object System.Windows.Media.Imaging.BitmapImage
    $bmp.BeginInit()
    $bmp.CacheOption = [System.Windows.Media.Imaging.BitmapCacheOption]::OnLoad
    $bmp.UriSource = New-Object System.Uri($bannerPath)
    $bmp.EndInit()
    $ImgBanner.Source = $bmp
}

# Colors
$bc          = New-Object System.Windows.Media.BrushConverter
$BrushOk     = $bc.ConvertFromString("#10B981")
$BrushWarn   = $bc.ConvertFromString("#F59E0B")
$BrushMiss   = $bc.ConvertFromString("#EF4444")
$BrushMuted  = $bc.ConvertFromString("#64748B")

# Initialize UI values
$TxtLiveClock.Text  = (Get-Date).ToString("HH:mm:ss  •  dd/MM/yyyy")
$TxtLine1.Text      = $cfg.line1
$TxtLine2.Text      = $cfg.line2
$TxtLine3.Text      = $cfg.line3
$TxtLine4.Text      = $cfg.line4
$TxtDl.Text         = Get-DownloadsDir $cfg

function Update-PreviewAndCounters {
    $pairs = @(
        @{ Box = $TxtLine1; Cnt = $Cnt1; Prev = $Prev1 },
        @{ Box = $TxtLine2; Cnt = $Cnt2; Prev = $Prev2 },
        @{ Box = $TxtLine3; Cnt = $Cnt3; Prev = $Prev3 },
        @{ Box = $TxtLine4; Cnt = $Cnt4; Prev = $Prev4 }
    )
    foreach ($p in $pairs) {
        $val = $p.Box.Text
        $len = $Iso8859_6.GetByteCount($val)
        $p.Cnt.Text = "$len/40"
        $p.Cnt.Foreground = if ($len -gt 38) { $BrushMiss } elseif ($len -gt 32) { $BrushWarn } else { $BrushMuted }
        $p.Prev.Text = if ($val.Length -gt 0) { $val } else { "—" }
    }
}

function Update-StatusCards {
    $firstDate = ""
    for ($i = 0; $i -lt 3; $i++) {
        if ($i -lt $cfg.targets.Count) {
            $st = Get-FileStatusInfo $cfg.targets[$i]
            $Infos[$i].Text = $st.Info
            $Dots[$i].Fill  = switch ($st.State) {
                "ok"      { $BrushOk }
                "stale"   { $BrushWarn }
                default   { $BrushMiss }
            }
            if (-not $firstDate -and $st.DateText -ne "--/--/----") { $firstDate = $st.DateText }
        }
    }
    $Prev5.Text = if ($firstDate) { $firstDate } else { (Get-Date).ToString("dd/MM/yyyy") }
}

function Append-Log([string]$msg) {
    $ts = (Get-Date).ToString("HH:mm:ss")
    $TxtLog.AppendText("[$ts] $msg`r`n")
    $TxtLog.ScrollToEnd()
}

function Save-UiToConfig {
    $cfg.line1         = $TxtLine1.Text.Trim()
    $cfg.line2         = $TxtLine2.Text.Trim()
    $cfg.line3         = $TxtLine3.Text.Trim()
    $cfg.line4         = $TxtLine4.Text.Trim()
    $cfg.downloads_dir = $TxtDl.Text.Trim()
    Save-Config $cfg
}

$TxtLine1.Add_TextChanged({ Update-PreviewAndCounters })
$TxtLine2.Add_TextChanged({ Update-PreviewAndCounters })
$TxtLine3.Add_TextChanged({ Update-PreviewAndCounters })
$TxtLine4.Add_TextChanged({ Update-PreviewAndCounters })

$BtnBrowseDl.Add_Click({
    $dlg = New-Object System.Windows.Forms.FolderBrowserDialog
    $dlg.SelectedPath = $TxtDl.Text
    if ($dlg.ShowDialog() -eq "OK") {
        $TxtDl.Text = $dlg.SelectedPath
        Save-UiToConfig
        Append-Log "تم تغيير فولدر التحميلات إلى: $($dlg.SelectedPath)"
    }
})

function Show-MsAccountDialog {
    $existing = Load-MsCredentials
    [xml]$lx = @"
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        Title="حساب مصراوي سات (العضوية الذهبية)" Width="440" Height="280"
        WindowStartupLocation="CenterOwner" FlowDirection="RightToLeft"
        Background="#0B1A30" Foreground="#F1F5F9" FontFamily="Segoe UI" ResizeMode="NoResize">
  <Grid Margin="18">
    <Grid.RowDefinitions>
      <RowDefinition Height="Auto"/>
      <RowDefinition Height="Auto"/>
      <RowDefinition Height="Auto"/>
      <RowDefinition Height="Auto"/>
      <RowDefinition Height="*"/>
    </Grid.RowDefinitions>
    <TextBlock Grid.Row="0" Text="بيانات حسابك تُحفظ مشفرة على جهازك فقط (DPAPI)" FontSize="12" Foreground="#F2B830" Margin="0,0,0,12"/>
    <StackPanel Grid.Row="1" Margin="0,0,0,10">
      <TextBlock Text="اسم المستخدم أو البريد:" FontSize="12" Foreground="#CBD5E1" Margin="0,0,0,4"/>
      <TextBox x:Name="TxtMsUser" Background="#0D1E36" Foreground="#F8FAFC" BorderBrush="#2A4A73" Padding="8,6" FontSize="13"/>
    </StackPanel>
    <StackPanel Grid.Row="2" Margin="0,0,0,14">
      <TextBlock Text="كلمة المرور:" FontSize="12" Foreground="#CBD5E1" Margin="0,0,0,4"/>
      <PasswordBox x:Name="TxtMsPass" Background="#0D1E36" Foreground="#F8FAFC" BorderBrush="#2A4A73" Padding="8,6" FontSize="13"/>
    </StackPanel>
    <StackPanel Grid.Row="3" Orientation="Horizontal" HorizontalAlignment="Left">
      <Button x:Name="BtnSaveMs" Content="حفظ واختبار الدخول" Background="#059669" Foreground="White" Padding="14,8" BorderThickness="0" Cursor="Hand" Margin="0,0,8,0"/>
      <Button x:Name="BtnClearMs" Content="مسح الحساب" Background="#7F1D1D" Foreground="White" Padding="12,8" BorderThickness="0" Cursor="Hand" Margin="0,0,8,0"/>
      <Button x:Name="BtnCloseMs" Content="إغلاق" Background="#163052" Foreground="#E2E8F0" Padding="12,8" BorderBrush="#2A4A73" BorderThickness="1" Cursor="Hand"/>
    </StackPanel>
    <TextBlock Grid.Row="4" x:Name="LblMsStatus" Text="" FontSize="11.5" Foreground="#94A3B8" VerticalAlignment="Bottom"/>
  </Grid>
</Window>
"@
    $lw = [Windows.Markup.XamlReader]::Load((New-Object System.Xml.XmlNodeReader $lx))
    $lw.Owner = $window
    $uBox = $lw.FindName("TxtMsUser")
    $pBox = $lw.FindName("TxtMsPass")
    $stLbl = $lw.FindName("LblMsStatus")
    if ($existing) {
        $uBox.Text = $existing.user
        $stLbl.Text = "يوجد حساب محفوظ حالياً: $($existing.user)"
    }
    $script:msSaved = $false
    $lw.FindName("BtnCloseMs").Add_Click({ $lw.Close() })
    $lw.FindName("BtnClearMs").Add_Click({
        Clear-MsCredentials
        $uBox.Text = ""; $pBox.Password = ""
        $stLbl.Text = "تم مسح بيانات الحساب المحفوظة."
        Append-Log "تم مسح حساب مصراوي سات المحفوظ محلياً."
    })
    $lw.FindName("BtnSaveMs").Add_Click({
        $u = $uBox.Text.Trim()
        $p = $pBox.Password
        if (-not $u -or -not $p) {
            $stLbl.Text = "من فضلك أدخل اسم المستخدم وكلمة المرور."
            return
        }
        try {
            $stLbl.Text = "جاري اختبار تسجيل الدخول..."
            $window.Dispatcher.Invoke([Action]{}, [System.Windows.Threading.DispatcherPriority]::Background)
            $null = Invoke-MsLogin $u $p
            Save-MsCredentials $u $p
            $script:msSaved = $true
            Append-Log "تم حفظ وتوثيق حساب مصراوي سات بنجاح ($u) مشفراً محلياً."
            $lw.Close()
        } catch {
            $stLbl.Text = $_.Exception.Message
        }
    })
    [void]$lw.ShowDialog()
    return $script:msSaved
}

$BtnMsAccount.Add_Click({
    [void](Show-MsAccountDialog)
})

$BtnAutoDownload.Add_Click({
    try {
        Save-UiToConfig
        $creds = Load-MsCredentials
        if ($null -eq $creds) {
            Append-Log "لا يوجد حساب مصراوي سات محفوظ — جاري فتح نافذة تسجيل الدخول..."
            if (-not (Show-MsAccountDialog)) { return }
            $creds = Load-MsCredentials
            if ($null -eq $creds) { return }
        }
        Append-Log "--- تسجيل الدخول إلى مصراوي سات ($($creds.user)) ---"
        $sess = Invoke-MsLogin $creds.user $creds.pass
        Append-Log "تم تسجيل الدخول بنجاح. جاري تحميل الملفات الثلاثة..."
        foreach ($t in $cfg.targets) {
            try {
                Append-Log (Download-MsFile $sess $t $cfg.backup_dir)
                $fp = Join-Path $t.folder $t.file_name
                Append-Log (Patch-BinSignature -FilePath $fp -BackupDir $cfg.backup_dir -Line1 $cfg.line1 -Line2 $cfg.line2 -Line3 $cfg.line3 -Line4 $cfg.line4 -DryRunMode $false)
            } catch {
                Append-Log "خطأ في [$($t.name)]: $($_.Exception.Message)"
            }
        }
        Update-StatusCards
        Append-Log "اكتمل التحديث التلقائي ووضع البصمة بنجاح!"
    } catch {
        Append-Log "خطأ: $($_.Exception.Message)"
    }
})

$BtnOpenLinks.Add_Click({
    Save-UiToConfig
    Append-Log "جاري فتح صفحات التحميل في المتصفح (مصراوي سات يتطلب تسجيل الدخول)..."
    foreach ($t in $cfg.targets) {
        Start-Process $t.url
        Append-Log "تم فتح: $($t.name)"
    }
    Append-Log "بعد تحميل الملفات من المتصفح، اضغط زر (2) سحب + وضع البصمة."
})

$BtnPullAndPatch.Add_Click({
    try {
        Save-UiToConfig
        Append-Log "--- سحب أحدث الملفات من التحميلات ---"
        Pull-FromDownloads $cfg $TxtDl.Text.Trim() | ForEach-Object { Append-Log $_ }
        Append-Log "--- تطبيق البصمة ---"
        foreach ($t in $cfg.targets) {
            $fp = Join-Path $t.folder $t.file_name
            Append-Log (Patch-BinSignature -FilePath $fp -BackupDir $cfg.backup_dir -Line1 $cfg.line1 -Line2 $cfg.line2 -Line3 $cfg.line3 -Line4 $cfg.line4 -DryRunMode $false)
        }
        Update-StatusCards
        Append-Log "اكتملت العملية بنجاح."
    } catch {
        Append-Log "خطأ: $($_.Exception.Message)"
    }
})

$BtnPatchOnly.Add_Click({
    try {
        Save-UiToConfig
        Append-Log "--- تطبيق البصمة على الملفات الحالية ---"
        foreach ($t in $cfg.targets) {
            $fp = Join-Path $t.folder $t.file_name
            Append-Log (Patch-BinSignature -FilePath $fp -BackupDir $cfg.backup_dir -Line1 $cfg.line1 -Line2 $cfg.line2 -Line3 $cfg.line3 -Line4 $cfg.line4 -DryRunMode $false)
        }
        Update-StatusCards
        Append-Log "اكتملت العملية بنجاح."
    } catch {
        Append-Log "خطأ: $($_.Exception.Message)"
    }
})

$BtnCopyUsb.Add_Click({
    try {
        $usbs = [System.IO.DriveInfo]::GetDrives() | Where-Object { $_.DriveType -eq 'Removable' -and $_.IsReady }
        if ($usbs.Count -eq 0) {
            [System.Windows.MessageBox]::Show("لم يتم العثور على أي فلاشة USB موصلة بالجهاز.", "نسخ للفلاشة", "OK", "Warning") | Out-Null
            Append-Log "تنبيه: لا توجد فلاشة USB موصلة."
            return
        }
        $drive = $usbs[0]
        if ($usbs.Count -gt 1) {
            $dlg = New-Object System.Windows.Forms.FolderBrowserDialog
            $dlg.Description = "اختر الفلاشة التي تريد النسخ إليها"
            $dlg.SelectedPath = $usbs[0].RootDirectory.FullName
            if ($dlg.ShowDialog() -ne "OK") { return }
            $usbDest = Join-Path $dlg.SelectedPath "ملفات قنوات أبو عمار"
        } else {
            $usbDest = Join-Path $drive.RootDirectory.FullName "ملفات قنوات أبو عمار"
        }
        if (-not (Test-Path -LiteralPath $usbDest)) {
            New-Item -ItemType Directory -Path $usbDest -Force | Out-Null
        }
        $copied = 0
        foreach ($t in $cfg.targets) {
            $src = Join-Path $t.folder $t.file_name
            if (-not (Test-Path -LiteralPath $src)) { continue }
            $st = Get-FileStatusInfo $t
            $safeDate = $st.DateText -replace '/', '-'
            $tag = Get-ShortTag $t
            $outName = "$($tag)_AbouAmmar_$safeDate.bin"
            Copy-Item -LiteralPath $src -Destination (Join-Path $usbDest $outName) -Force
            Append-Log "تم النسخ للفلاشة: $outName"
            $copied++
        }
        if ($copied -gt 0) {
            Append-Log "اكتمل نسخ $copied ملفات إلى: $usbDest"
            Start-Process "explorer.exe" $usbDest
        }
    } catch {
        Append-Log "خطأ أثناء النسخ للفلاشة: $($_.Exception.Message)"
    }
})

$BtnRestoreBak.Add_Click({
    try {
        if (-not (Test-Path -LiteralPath $cfg.backup_dir)) {
            [System.Windows.MessageBox]::Show("لا توجد نسخ احتياطية حتى الآن.", "استرجاع نسخة", "OK", "Information") | Out-Null
            return
        }
        $baks = Get-ChildItem -LiteralPath $cfg.backup_dir -File -Filter "*.bin" | Sort-Object LastWriteTime -Descending
        if ($baks.Count -eq 0) {
            [System.Windows.MessageBox]::Show("لا توجد نسخ احتياطية حتى الآن.", "استرجاع نسخة", "OK", "Information") | Out-Null
            return
        }

        [xml]$rx = @"
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        Title="استرجاع نسخة احتياطية" Width="560" Height="390"
        WindowStartupLocation="CenterOwner" FlowDirection="RightToLeft"
        Background="#0B1A30" Foreground="#F1F5F9" FontFamily="Segoe UI">
  <Grid Margin="16">
    <Grid.RowDefinitions>
      <RowDefinition Height="Auto"/>
      <RowDefinition Height="*"/>
      <RowDefinition Height="Auto"/>
    </Grid.RowDefinitions>
    <TextBlock Grid.Row="0" Text="اختر النسخة الاحتياطية المطلوب استرجاعها:" FontSize="13.5" FontWeight="SemiBold" Foreground="#F2B830" Margin="0,0,0,10"/>
    <ListBox Grid.Row="1" x:Name="LstBaks" Background="#112541" Foreground="#F8FAFC" BorderBrush="#2A4A73" FontSize="12" Padding="4"/>
    <StackPanel Grid.Row="2" Orientation="Horizontal" HorizontalAlignment="Left" Margin="0,12,0,0">
      <Button x:Name="BtnDoRestore" Content="استرجاع النسخة المحددة" Background="#059669" Foreground="White" Padding="16,8" BorderThickness="0" Cursor="Hand" Margin="0,0,8,0"/>
      <Button x:Name="BtnCancelRestore" Content="إلغاء" Background="#163052" Foreground="#E2E8F0" Padding="14,8" BorderBrush="#2A4A73" BorderThickness="1" Cursor="Hand"/>
    </StackPanel>
  </Grid>
</Window>
"@
        $rw = [Windows.Markup.XamlReader]::Load((New-Object System.Xml.XmlNodeReader $rx))
        $rw.Owner = $window
        $lst = $rw.FindName("LstBaks")
        foreach ($b in $baks) {
            $kb = [Math]::Round($b.Length / 1024, 1)
            $lst.Items.Add("$($b.Name)  —  $kb KB  ($($b.LastWriteTime.ToString('yyyy/MM/dd HH:mm')))") | Out-Null
        }
        $lst.SelectedIndex = 0
        $rw.FindName("BtnCancelRestore").Add_Click({ $rw.Close() })
        $rw.FindName("BtnDoRestore").Add_Click({
            $idx = $lst.SelectedIndex
            if ($idx -lt 0) { return }
            $sel = $baks[$idx]
            $target = $null
            foreach ($t in $cfg.targets) {
                $base = [IO.Path]::GetFileNameWithoutExtension($t.file_name)
                if ($sel.Name.StartsWith($base, [StringComparison]::OrdinalIgnoreCase)) { $target = $t; break }
            }
            if ($null -eq $target) {
                [System.Windows.MessageBox]::Show("لم يتم التعرف على الملف الأصلي لهذه النسخة.", "تنبيه", "OK", "Warning") | Out-Null
                return
            }
            $dest = Join-Path $target.folder $target.file_name
            Copy-Item -LiteralPath $sel.FullName -Destination $dest -Force
            Append-Log "تم استرجاع النسخة: $($sel.Name) -> $($target.name)"
            Update-StatusCards
            $rw.Close()
        })
        [void]$rw.ShowDialog()
    } catch {
        Append-Log "خطأ أثناء الاسترجاع: $($_.Exception.Message)"
    }
})

$BtnDkEditor.Add_Click({
    if (Test-Path -LiteralPath $cfg.editors.dk) { Start-Process -FilePath $cfg.editors.dk } else { Append-Log "برنامج داكي غير موجود." }
})

$BtnHspEditor.Add_Click({
    if (Test-Path -LiteralPath $cfg.editors.hsp) { Start-Process -FilePath $cfg.editors.hsp } else { Append-Log "برنامج فانيلا غير موجود." }
})

$BtnOpenOut.Add_Click({
    Start-Process "explorer.exe" "D:\Timer & LM\ملفات القنوات"
})

$BtnClearLog.Add_Click({
    $TxtLog.Clear()
})

# --- Live Real-Time Clock Timer (updates every second) ---
$clockTimer = New-Object System.Windows.Threading.DispatcherTimer
$clockTimer.Interval = [TimeSpan]::FromSeconds(1)
$clockTimer.Add_Tick({
    $TxtLiveClock.Text = (Get-Date).ToString("HH:mm:ss  •  dd/MM/yyyy")
})

# --- Smooth GPU-Accelerated Animations on Window Loaded ---
$window.Add_Loaded({
    $sine = New-Object System.Windows.Media.Animation.SineEase
    $sine.EasingMode = [System.Windows.Media.Animation.EasingMode]::EaseInOut

    # 1. Gentle window fade-in
    $fadeIn = New-Object System.Windows.Media.Animation.DoubleAnimation(0, 1, [TimeSpan]::FromMilliseconds(450))
    $fadeIn.EasingFunction = $sine
    $window.BeginAnimation([System.Windows.UIElement]::OpacityProperty, $fadeIn)

    # 2. Subtle breathing logo zoom (1.00 -> 1.045)
    $zoom = New-Object System.Windows.Media.Animation.DoubleAnimation(1.0, 1.045, [TimeSpan]::FromSeconds(4.2))
    $zoom.AutoReverse = $true
    $zoom.RepeatBehavior = [System.Windows.Media.Animation.RepeatBehavior]::Forever
    $zoom.EasingFunction = $sine
    $BannerScale.BeginAnimation([System.Windows.Media.ScaleTransform]::ScaleXProperty, $zoom)
    $BannerScale.BeginAnimation([System.Windows.Media.ScaleTransform]::ScaleYProperty, $zoom)

    # 3. Soft pulsing gold glow on banner border
    $glow = New-Object System.Windows.Media.Animation.DoubleAnimation(0.18, 0.52, [TimeSpan]::FromSeconds(2.8))
    $glow.AutoReverse = $true
    $glow.RepeatBehavior = [System.Windows.Media.Animation.RepeatBehavior]::Forever
    $glow.EasingFunction = $sine
    $BannerGlow.BeginAnimation([System.Windows.Media.Effects.DropShadowEffect]::OpacityProperty, $glow)

    # 4. Sweeping gold light sheen across banner
    $sheen = New-Object System.Windows.Media.Animation.DoubleAnimation(-260, 1080, [TimeSpan]::FromSeconds(6.5))
    $sheen.RepeatBehavior = [System.Windows.Media.Animation.RepeatBehavior]::Forever
    $sheen.EasingFunction = $sine
    $SheenTranslate.BeginAnimation([System.Windows.Media.TranslateTransform]::XProperty, $sheen)

    # 5. Pulsing live clock indicator dot
    $pulse = New-Object System.Windows.Media.Animation.DoubleAnimation(0.3, 1.0, [TimeSpan]::FromSeconds(0.9))
    $pulse.AutoReverse = $true
    $pulse.RepeatBehavior = [System.Windows.Media.Animation.RepeatBehavior]::Forever
    $LiveDot.BeginAnimation([System.Windows.UIElement]::OpacityProperty, $pulse)

    $clockTimer.Start()
})

$window.Add_Closed({
    $clockTimer.Stop()
})

Update-PreviewAndCounters
Update-StatusCards
Append-Log "جاهز. اضغط (1) للتحميل التلقائي وإضافة البصمة مباشرة، أو استخدم السحب من التحميلات."
[void]$window.ShowDialog()
