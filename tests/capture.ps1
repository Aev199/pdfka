Add-Type -AssemblyName System.Drawing
Add-Type @'
using System;
using System.Runtime.InteropServices;
public class Win {
  [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr h,int msg,IntPtr w,IntPtr l);
  [DllImport("user32.dll")] static extern IntPtr GetWindow(IntPtr h, uint cmd);
  public static IntPtr OpenDialog(IntPtr owner) {
    IntPtr dialog = IntPtr.Zero;
    while ((dialog = FindWindowEx(IntPtr.Zero, dialog, "#32770", IntPtr.Zero)) != IntPtr.Zero) {
      if (GetWindow(dialog, 4) == owner && IsWindowVisible(dialog)) return dialog; // GW_OWNER
    }
    return IntPtr.Zero;
  }
  [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr h, IntPtr dc, uint flags);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h,[Out] int[] rect);
  [DllImport("user32.dll",CharSet=CharSet.Unicode)] public static extern IntPtr FindWindowEx(IntPtr parent,IntPtr prev,string cls,IntPtr title);
  [DllImport("user32.dll")] public static extern IntPtr SendMessage(IntPtr h,int msg,IntPtr w,IntPtr l);
  [DllImport("user32.dll",CharSet=CharSet.Unicode,EntryPoint="SendMessageW",ExactSpelling=true)]
  static extern IntPtr SendText(IntPtr h,int msg,IntPtr w,string text);
  [DllImport("user32.dll")] static extern int GetDlgCtrlID(IntPtr h);
  public static bool SelectTool(IntPtr dock, int tool) {
    IntPtr combo = IntPtr.Zero;
    while ((combo=FindWindowEx(dock,combo,"ComboBox",IntPtr.Zero)) != IntPtr.Zero) {
      if (SendMessage(combo,0x146,IntPtr.Zero,IntPtr.Zero).ToInt64()!=9) continue;
      if (SendText(combo,0x158,new IntPtr(-1),"1:500").ToInt64()>=0) continue;
      if (SendMessage(combo,0x14E,new IntPtr(tool),IntPtr.Zero).ToInt64()!=tool) return false;
      SendMessage(dock,0x111,new IntPtr((GetDlgCtrlID(combo)&65535) | (1<<16)),combo);
      return true;
    }
    return false;
  }
  public static bool CheckScale(IntPtr dock, bool select) {
    return CheckCombo(dock, "1:500", "1:500", select);
  }
  public static bool CheckCombo(IntPtr dock, string marker, string item, bool select) {
    IntPtr combo = IntPtr.Zero;
    while ((combo=FindWindowEx(dock,combo,"ComboBox",IntPtr.Zero)) != IntPtr.Zero) {
      if (SendText(combo,0x158,new IntPtr(-1),marker).ToInt64()<0) continue;
      var idx=SendText(combo,0x158,new IntPtr(-1),item); // CB_FINDSTRINGEXACT
      if (idx.ToInt64()<0) continue;
      if (!select) return SendMessage(combo,0x147,IntPtr.Zero,IntPtr.Zero)==idx; // CB_GETCURSEL
      if (SendMessage(combo,0x14E,idx,IntPtr.Zero)!=idx) return false;
      SendMessage(dock,0x111,new IntPtr((GetDlgCtrlID(combo)&65535) | (1<<16)),combo);
      return true;
    }
    return false;
  }
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hwnd);
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
  [DllImport("user32.dll")] public static extern bool SetCursorPos(int x,int y);
}
'@
[Win]::SetProcessDPIAware()
New-Item -Type Directory shots
function Save-PdfkaWindow($handle,$name,$flags) {
  $r = [int[]]::new(4)
  [Win]::GetWindowRect($handle,$r)
  $bitmap = [Drawing.Bitmap]::new(($r[2]-$r[0]),($r[3]-$r[1]))
  $g = [Drawing.Graphics]::FromImage($bitmap)
  $dc=$g.GetHdc()
  [Win]::PrintWindow($handle,$dc,$flags)
  $g.ReleaseHdc($dc)
  $g.Dispose()
  $bitmap.Save("$pwd\shots\$name.png",[Drawing.Imaging.ImageFormat]::Png)
  $bitmap.Dispose()
}

# Compare only the diagram interior and the percent label, excluding window focus and cursor effects.
function Get-PixelSignature($name,$x0,$y0,$width,$height,$step) {
    $image = [Drawing.Bitmap]::new("$pwd/shots/$name.png")
    try {
        $pixels = [Collections.Generic.List[int]]::new()
        for ($y=$y0; $y -lt $y0+$height; $y+=$step) {
            for ($x=$x0; $x -lt $x0+$width; $x+=$step) {
                $pixels.Add($image.GetPixel($x,$y).ToArgb())
            }
        }
        return [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes(($pixels -join ',')))
    } finally { $image.Dispose() }
}

foreach ($mode in 1,0) {
    $env:SUMATRA_WORKSPACE_PROTOTYPE="$mode"
    $p = Start-Process .\dist\SumatraPDF.exe -ArgumentList '-for-testing -lang ru -zoom fitpage Site-plan.pdf' -PassThru
    try {
        Start-Sleep -Seconds 5
        $p.Refresh()
        $h = $p.MainWindowHandle
        if ($h -eq [IntPtr]::Zero) { throw "Missing frame, exit code $($p.ExitCode)" }
        Save-PdfkaWindow $h "open-$mode" 2
        $bar = [Win]::FindWindowEx($h,0,'SUMATRA_VIRT_TOOLBAR',0)
        if ($bar -eq [IntPtr]::Zero) { throw 'No toolbar' }
        $r = [int[]]::new(4)
        [Win]::GetWindowRect($bar,$r)
        $r | Out-File "shots/bounds-$mode.txt"
        $top = [Win]::FindWindowEx($h,0,'PDFKA_WORKSPACE',0)
        if (!$mode -and ($top -ne [IntPtr]::Zero)) { throw 'Classic launcher created workspace' }
        if ($mode) {
            if ($top -eq [IntPtr]::Zero) { throw 'Missing workspace' }
            $nav = $bar
            $bar = $top
            $bottom = [int[]]::new(4)
            [Win]::GetWindowRect($nav,$bottom)
            [Win]::GetWindowRect($bar,$r)
            $r | Out-File 'shots/top.txt'
            if ($bottom[1] -le $r[3]) { throw 'Navigation must be below workspace' }
            Save-PdfkaWindow $bar "view" 2
            $frame = [int[]]::new(4)
            [Win]::GetWindowRect($h,$frame)
            if ([Math]::Abs(($frame[2]-$frame[0])-($r[2]-$r[0])) -gt 32 -or ($r[3]-$r[1]) -gt 160 -or ($r[3]-$r[1]) -lt 25) {
                throw "Unexpected toolbar bounds: $r"
            }
            # Normal Maximize command after the untouched direct-open capture.
            [Win]::SendMessage($h,274,61488,0)
            Start-Sleep -Seconds 2
            Save-PdfkaWindow $h "maximized" 2
            [Win]::GetWindowRect($bar,$r)
            $r | Out-File "shots/max-bounds.txt"
            $canvas = [Win]::FindWindowEx($h,0,'SUMATRA_PDF_CANVAS',0)
            if ($canvas -eq [IntPtr]::Zero) { throw 'No PDF canvas' }
            $rail = [Win]::FindWindowEx($h,0,'PDFKA_RAIL',0)
            if (![Win]::IsWindowVisible($rail)) { throw 'Missing PDF navigation rail' }
            $left = [int[]]::new(4)
            [Win]::GetWindowRect($rail,$left)
            $namedWidth = $left[2] - $left[0]
            # CmdMeasure from the pinned Commands.h. Reopen at the same size to catch stale slot bounds.
            foreach ($pass in 1,2) {
                [Win]::SendMessage($h,273,560,0)
                Start-Sleep -Milliseconds 900
                Save-PdfkaWindow $h "measurement-$pass" 2
                $dock = [Win]::FindWindowEx($h,0,'PDFKA_MEASUREMENT',0)
                if ($dock -eq [IntPtr]::Zero) { throw 'Missing measurement dock on maximized PDF' }
                $panel = [int[]]::new(4)
                [Win]::GetWindowRect($dock,$panel)
                if ($panel[2] -le $panel[0] -or $panel[3] -le $panel[1] -or $panel[1] -lt $r[3]) {
                    throw "Unexpected measurement panel bounds: $panel"
                }
                $sheet = [int[]]::new(4)
                [Win]::GetWindowRect($canvas,$sheet)
                [Win]::GetWindowRect($rail,$left)
                $compactWidth = $left[2] - $left[0]
                if ($compactWidth -le 0 -or $compactWidth -ge $namedWidth) { throw 'Rail did not shrink for measurement' }
                if ($sheet[0] -lt $left[2]) { throw 'Rail obscures the document' }
                if ($sheet[2] -gt $panel[0]) { throw 'The measurement dock overlaps the canvas' }
                if ($pass -eq 1) {
                    if (![Win]::CheckScale($dock,$true)) { throw 'Cannot select scale 1:500' }
                    $width = $sheet[2] - $sheet[0]
                    $height = $sheet[3] - $sheet[1]
                    foreach ($fraction in 0.34,0.62) {
                        $pt = ([int]($height * 0.5) -shl 16) + [int]($width * $fraction)
                        [Win]::SendMessage($canvas,513,1,$pt)
                        [Win]::SendMessage($canvas,514,0,$pt)
                    }
                    Start-Sleep -Milliseconds 500
                    Save-PdfkaWindow $h 'dimension' 2
                    # Clipboard checks run only on the hosted runner with our synthetic document.
                    if ($env:GITHUB_ACTIONS -eq 'true') {
                        $copyPoint = (26 -shl 16) + ($panel[2] - $panel[0] - 52)
                        [Win]::SendMessage($dock,512,0,$copyPoint)
                        [Win]::SendMessage($dock,513,1,$copyPoint)
                        [Win]::SendMessage($dock,514,0,$copyPoint)
                        Start-Sleep -Milliseconds 300
                        Save-PdfkaWindow $h 'copied' 2
                        if ((Get-Clipboard -Raw) -notmatch '\d+[.,]?\d* m') { throw 'Missing dimension in clipboard' }
                    }
                    # Add another completed line and inspect the journal.
                    foreach ($fraction in 0.46,0.75) {
                        $pt = ([int]($height * 0.60) -shl 16) + [int]($width * $fraction)
                        [Win]::SendMessage($canvas,513,1,$pt)
                        [Win]::SendMessage($canvas,514,0,$pt)
                    }
                    Save-PdfkaWindow $h "before-journal" 2
                    $journalPoint = (26 -shl 16) + ($panel[2] - $panel[0] - 140)
                    [Win]::SendMessage($dock,512,0,$journalPoint)
                    [Win]::SendMessage($dock,513,1,$journalPoint)
                    [Win]::SendMessage($dock,514,0,$journalPoint)
                    Start-Sleep -Milliseconds 400
                    Save-PdfkaWindow $h 'journal' 2
                    $combo = [Win]::FindWindowEx($dock,0,'ComboBox',0)
                    if ([Win]::IsWindowVisible($combo)) { throw 'Journal did not replace settings' }
                    # Return to the parameters. The calibration tests below verify the controls.
                    [Win]::SendMessage($dock,513,1,$journalPoint)
                    [Win]::SendMessage($dock,514,0,$journalPoint)
                    Start-Sleep -Milliseconds 400
                    if (![Win]::IsWindowVisible($combo)) { throw 'Settings did not return from journal' }
                    Save-PdfkaWindow $h "after-journal" 2
                    [Win]::GetWindowRect($h,$frame)
                    $settingsX = $panel[0] - $frame[0] + 12
                    $settingsY = $panel[1] - $frame[1] + 124
                    $beforeSettings = Get-PixelSignature 'before-journal' $settingsX $settingsY 270 185 1
                    $afterSettings = Get-PixelSignature 'after-journal' $settingsX $settingsY 270 185 1
                    if ($beforeSettings -cne $afterSettings) { throw 'Settings changed visually on journal round trip' }
                    # Reopen the journal from the restored parameter view.
                    [Win]::SendMessage($dock,513,1,$journalPoint)
                    [Win]::SendMessage($dock,514,0,$journalPoint)
                    Start-Sleep -Milliseconds 400
                    Save-PdfkaWindow $h 'journal-reopened' 2
                    [Win]::SendMessage($dock,513,1,$journalPoint)
                    [Win]::SendMessage($dock,514,0,$journalPoint)
                    Start-Sleep -Milliseconds 400
                    if (![Win]::SelectTool($dock,4)) { throw 'Cannot select calibration' }
                    Start-Sleep -Milliseconds 400
                    Save-PdfkaWindow $h 'calibration' 2
                    if (![Win]::SelectTool($dock,0)) { throw 'Cannot restore length tool' }
                }
                if (![Win]::CheckScale($dock,$false)) { throw "Lost scale 1:500 on pass $pass" }
                if ($pass -eq 2) {
                    # Navigate the drawing with a measurement present.
                    $cx = [int](($sheet[2] - $sheet[0]) / 2)
                    $cy = [int](($sheet[3] - $sheet[1]) / 2)
                    $screenPoint = (($sheet[1] + $cy) -shl 16) + $sheet[0] + $cx
                    foreach ($step in 1..5) {
                        [Win]::SendMessage($canvas,522,(120 -shl 16),$screenPoint)
                        Start-Sleep -Milliseconds 100
                    }
                    Start-Sleep -Milliseconds 450
                    Save-PdfkaWindow $h 'zoom' 2
                    $anchor = ($cy -shl 16) + $cx
                    [Win]::SendMessage($canvas,519,16,$anchor)
                    [Win]::SendMessage($canvas,512,16,($anchor - 90))
                    [Win]::SendMessage($canvas,520,0,($anchor - 90))
                    Start-Sleep -Milliseconds 500
                    Save-PdfkaWindow $h 'pan' 2
                    [Win]::SendMessage($canvas,521,16,$anchor)
                    [Win]::SendMessage($canvas,520,0,$anchor)
                    Start-Sleep -Milliseconds 600
                    Save-PdfkaWindow $h 'fit' 2
                }
                [Win]::SendMessage($h,273,560,0)
                Start-Sleep -Milliseconds 750
                if ([Win]::FindWindowEx($h,0,'PDFKA_MEASUREMENT',0) -ne [IntPtr]::Zero) { throw 'Measurement panel not closed' }
            }
            [Win]::GetWindowRect($rail,$left)
            if (($left[2] - $left[0]) -ne $namedWidth) { throw 'Rail did not restore labels' }
            # Open thumbnails through the first rail button.
            $railPoint = (22 -shl 16) + [int](($left[2] - $left[0]) / 2)
            [Win]::SendMessage($rail,512,0,$railPoint)
            [Win]::SendMessage($rail,513,1,$railPoint)
            [Win]::SendMessage($rail,514,0,$railPoint)
            Start-Sleep -Seconds 1
            Save-PdfkaWindow $h 'navigation' 2
            [Win]::GetWindowRect($canvas,$sheet)
            if ($sheet[0] -le $left[2]) { throw 'Thumbnail command did not open the sidebar' }
            # Locate the slider by its unfilled track on the standard light CI desktop.
            Save-PdfkaWindow $nav 'slider-start' 2
            $img = [Drawing.Bitmap]::new("$pwd/shots/slider-start.png")
            try {
                $y = [int]($img.Height / 2) - 1
                $span = 0
                for ($x=0; $x -lt $img.Width; $x++) {
                    $c = $img.GetPixel($x,$y)
                    if ($c.R -eq 216 -and $c.G -eq 226 -and $c.B -eq 232) { $span++ }
                    else { $span = 0 }
                    if ($span -eq 48) { break }
                }
                if ($span -ne 48) { throw 'Zoom track missing' }
            } finally { $img.Dispose() }
            $pt = ($y -shl 16) + $x
            [Win]::SendMessage($nav,513,1,$pt-24)
            [Win]::SendMessage($nav,512,1,$pt)
            Start-Sleep -Milliseconds 300
            Save-PdfkaWindow $h 'zoom-preview' 2
            [Win]::SendMessage($nav,514,0,$pt)
            Start-Sleep -Milliseconds 800
            Save-PdfkaWindow $h 'zoom-applied' 2
            [Win]::GetWindowRect($h,$frame)
            [Win]::GetWindowRect($nav,$bottom)
            $docX = $sheet[0] - $frame[0] + 60
            $docY = [int](($sheet[1]+$sheet[3])/2) - $frame[1] - 60
            $labelX = $bottom[0] - $frame[0] + $x + 67
            $labelY = $bottom[1] - $frame[1] + $y - 9
            $states = 'navigation','zoom-preview','zoom-applied'
            $docs = foreach ($state in $states) { Get-PixelSignature $state $docX $docY 280 120 4 }
            $labels = foreach ($state in $states) { Get-PixelSignature $state $labelX $labelY 50 18 1 }
            if ($labels[0] -ceq $labels[1]) { throw 'No percentage preview during drag' }
            if ($docs[0] -cne $docs[1]) { throw 'Drawing changed before release' }
            if ($docs[1] -ceq $docs[2]) { throw 'Zoom did not apply on release' }
        }
    } finally {
        if (!$p.HasExited) {
            $p.CloseMainWindow()
            if (!$p.WaitForExit(3000)) { $p.Kill() }
        }
    }
}

# Fresh profiles avoid opening or recording the operator's own history.
$env:SUMATRA_WORKSPACE_PROTOTYPE='1'
$sample = Join-Path $env:TEMP ("pdfka-ui-" + [guid]::NewGuid())
New-Item -Type Directory $sample | Out-Null
Copy-Item Site-plan.pdf "$sample/Utilities.pdf"
foreach ($scene in 'tabs','home') {
    $profile = Join-Path $sample $scene
    New-Item -Type Directory $profile | Out-Null
    $argsUI = "-for-testing -lang ru -appdata `"$profile`""
    if ($scene -eq 'tabs') { $argsUI += " -zoom fitpage Site-plan.pdf `"$sample/Utilities.pdf`"" }
    $app = Start-Process .\dist\SumatraPDF.exe -ArgumentList $argsUI -PassThru
    try {
        Start-Sleep -Seconds 4
        $app.Refresh()
        $frameH = $app.MainWindowHandle
        if ($frameH -eq [IntPtr]::Zero) { throw "No $scene frame" }
        Save-PdfkaWindow $frameH "$scene-small" 2
        [Win]::SendMessage($frameH,274,61488,0)
        Start-Sleep -Seconds 1
        Save-PdfkaWindow $frameH $scene 2
        $docBar = [Win]::FindWindowEx($frameH,0,'SUMATRA_VIRT_TOOLBAR',0)
        if ($scene -eq 'tabs') {
            [Win]::SendMessage($frameH,273,513,0) # CmdGoToHomePage
            Start-Sleep -Milliseconds 900
            Save-PdfkaWindow $frameH 'recent' 2
            if ([Win]::IsWindowVisible($docBar)) { throw 'Document bar on Home' }
            [Win]::SendMessage($frameH,273,373,0) # CmdNextTab
            Start-Sleep -Milliseconds 900
            Save-PdfkaWindow $frameH 'back-to-pdf' 2
            if (![Win]::IsWindowVisible($docBar)) { throw 'Missing navigation after Home' }
        }
        if ($scene -eq 'home') {
            if ([Win]::IsWindowVisible($docBar)) { throw 'Document bar on first start' }
            $view = [Win]::FindWindowEx($frameH,0,'SUMATRA_PDF_CANVAS',0)
            Save-PdfkaWindow $view 'home-view' 2
            $bmp = [Drawing.Bitmap]::new("$pwd/shots/home-view.png")
            try {
                $x = [int]($bmp.Width/2) - 88
                $y = [int]($bmp.Height/2)
                while ($y -lt $bmp.Height -and ($bmp.GetPixel($x,$y).ToArgb() -band 0xffffff) -ne 0x006d69) { $y++ }
                if ($y -ge $bmp.Height) { throw 'No open document button' }
                $pt = (($y+15) -shl 16) + [int]($bmp.Width/2)
            } finally { $bmp.Dispose() }
            if ([Win]::OpenDialog($frameH) -ne [IntPtr]::Zero) { throw 'Unexpected dialog before Home click' }
            [Win]::SendMessage($view,512,0,$pt)
            if (![Win]::PostMessage($view,513,1,$pt) -or ![Win]::PostMessage($view,514,0,$pt)) {
                throw 'Cannot send the Home click'
            }
            # Shell startup and activation can lag on hosted runners. Require the visible
            # standard dialog owned by this frame, without accepting an unrelated popup.
            $wait = [Diagnostics.Stopwatch]::StartNew()
            do {
                Start-Sleep -Milliseconds 100
                if ($app.HasExited) { throw "Home closed before file selection, exit code $($app.ExitCode)" }
                $dialog = [Win]::OpenDialog($frameH)
            } while ($dialog -eq [IntPtr]::Zero -and $wait.ElapsedMilliseconds -lt 12000)
            if ($dialog -eq [IntPtr]::Zero) { throw 'Home click did not open a visible file dialog within 12 s' }
            Write-Host "Home dialog visible after $($wait.ElapsedMilliseconds) ms"
            [Win]::PostMessage($dialog,16,0,0)
            Start-Sleep -Milliseconds 500
        }
    } finally {
        if (!$app.HasExited) {
            [Win]::PostMessage($app.MainWindowHandle,16,0,0)
            if (!$app.WaitForExit(3000)) { $app.Kill() }
        }
    }
}
# Exercise the actual native controls on two sheets with identical geometry but
# different preset scales, a shared display unit and three decimal places.
$scaleProfile = Join-Path $sample 'scales'
New-Item -Type Directory $scaleProfile | Out-Null
# Unlike the other ad-hoc screenshots this isolated profile must save settings.
# -for-testing explicitly disables all normal persistence.
$settingsPath = Join-Path $scaleProfile 'SumatraPDF-settings.txt'
"RestoreSession = false`nCheckForUpdates = false`nReuseInstance = false" | Set-Content $settingsPath -Encoding utf8
foreach ($round in 1,2) {
    $app = Start-Process .\dist\SumatraPDF.exe -ArgumentList "-lang ru -appdata `"$scaleProfile`" -view `"single page`" -zoom fitpage Multi-scale.pdf" -PassThru
    try {
        Start-Sleep -Seconds 4
        $app.Refresh()
        $h = $app.MainWindowHandle
        if ($h -eq [IntPtr]::Zero) { throw 'Missing multi-sheet frame' }
        [Win]::SendMessage($h,274,61488,0)
        Start-Sleep -Milliseconds 800
        [Win]::SendMessage($h,273,560,0)
        Start-Sleep -Milliseconds 800
        $dock = [Win]::FindWindowEx($h,0,'PDFKA_MEASUREMENT',0)
        $canvas = [Win]::FindWindowEx($h,0,'SUMATRA_PDF_CANVAS',0)
        if ($dock -eq [IntPtr]::Zero) { throw 'Missing multi-sheet measurement dock' }
        [Win]::SendMessage($h,273,260,0) # previous page (always start on page 1)
        Start-Sleep -Milliseconds 500
        $values = @()
        foreach ($page in 1,2) {
            if ($page -eq 2) {
                [Win]::SendMessage($h,273,259,0)
                Start-Sleep -Milliseconds 700
            }
            if ($round -eq 2) { Save-PdfkaWindow $h "restored-sheet-$page" 2 }
            $preset = if ($page -eq 1) { '1:500' } else { '1:100' }
            if (![Win]::CheckCombo($dock,'1:500',$preset,($round -eq 1))) { throw "Scale not retained on page $page, round $round" }
            if (![Win]::CheckCombo($dock,'mm','cm',($round -eq 1))) { throw 'Display units not retained' }
            if (![Win]::CheckCombo($dock,'0','3',($round -eq 1))) { throw 'Precision not retained' }
            $sheet = [int[]]::new(4)
            [Win]::GetWindowRect($canvas,$sheet)
            if ($round -eq 1) {
                foreach ($fraction in 0.34,0.62) {
                    $pt = ([int](($sheet[3]-$sheet[1])*0.5) -shl 16) + [int](($sheet[2]-$sheet[0])*$fraction)
                    [Win]::SendMessage($canvas,513,1,$pt)
                    [Win]::SendMessage($canvas,514,0,$pt)
                }
            }
            Start-Sleep -Milliseconds 400
            Save-PdfkaWindow $h "scale-$round-sheet-$page" 2
            $panel = [int[]]::new(4)
            [Win]::GetWindowRect($dock,$panel)
            $copy = (26 -shl 16) + ($panel[2]-$panel[0]-52)
            [Win]::SendMessage($dock,512,0,$copy)
            [Win]::SendMessage($dock,513,1,$copy)
            [Win]::SendMessage($dock,514,0,$copy)
            Start-Sleep -Milliseconds 250
            $text = Get-Clipboard -Raw
            if ($text -notmatch '^(\d+\.\d{3}) cm') { throw "Expected 3 decimal cm on sheet ${page}: $text" }
            $values += [double]::Parse($Matches[1],[Globalization.CultureInfo]::InvariantCulture)
        }
        if ([Math]::Abs($values[0]/$values[1]-5) -gt 0.05) { throw "Different sheet scales did not yield 5:1: $values" }
        $journal = (26 -shl 16) + ($panel[2]-$panel[0]-140)
        [Win]::SendMessage($dock,512,0,$journal)
        [Win]::SendMessage($dock,513,1,$journal)
        [Win]::SendMessage($dock,514,0,$journal)
        Start-Sleep -Milliseconds 400
        Save-PdfkaWindow $h "scale-$round-journal" 2
    } finally {
        if (!$app.HasExited) {
            $app.CloseMainWindow()
            if (!$app.WaitForExit(4000)) { $app.Kill(); throw 'Multi-sheet app did not close cleanly' }
        }
    }
    if ($round -eq 1) {
        $saved = Get-Content $settingsPath -Raw
        if ($saved -notmatch 'MeasurementPageScales = 3,2;1,[^;]+,m;2,[^;\r\n]+,m') {
            throw 'Per-sheet scale settings were not serialized'
        }
        if ($saved -notmatch 'Measurements = 1,0,') { throw 'Measurements were not serialized' }
    }
}
# Native snapping test. The endpoints and midpoint must produce the exact
# mathematical length even though the test deliberately clicks off the line.
$snapsProfile = Join-Path $sample 'snapping'
New-Item -Type Directory $snapsProfile | Out-Null
$app = Start-Process .\dist\SumatraPDF.exe -ArgumentList "-for-testing -lang ru -appdata `"$snapsProfile`" -view `"single page`" -zoom fitpage Snap-plan.pdf" -PassThru
function Move-SnapCursor($canvas,$x,$y) {
    $rect = [int[]]::new(4)
    [Win]::GetWindowRect($canvas,$rect)
    [Win]::SetCursorPos($rect[0]+$x,$rect[1]+$y)
    [Win]::SendMessage($canvas,512,0,(($y -shl 16)+$x))
    Start-Sleep -Milliseconds 350
}
function Click-SnapCursor($canvas,$x,$y) {
    $pt = ($y -shl 16)+$x
    [Win]::SendMessage($canvas,513,1,$pt)
    [Win]::SendMessage($canvas,514,0,$pt)
    Start-Sleep -Milliseconds 300
}
function Check-SnapMarker($canvas,$name,$x,$y) {
    Save-PdfkaWindow $canvas "$name-detail" 2
    $image = [Drawing.Bitmap]::new("$pwd/shots/$name-detail.png")
    try {
        $hits=0
        for ($j=[Math]::Max(0,$y-13); $j -lt [Math]::Min($image.Height,$y+14); $j++) {
            for ($i=[Math]::Max(0,$x-13); $i -lt [Math]::Min($image.Width,$x+14); $i++) {
                $c=$image.GetPixel($i,$j)
                if ($c.R -lt 35 -and $c.G -gt 65 -and $c.G -lt 150 -and $c.B -gt 65 -and $c.B -lt 150) { $hits++ }
            }
        }
        if ($hits -lt 8) { throw "Missing native snap marker: $name ($hits pixels)" }
    } finally { $image.Dispose() }
}
function Read-SnapResult($dock) {
    $panel = [int[]]::new(4)
    [void][Win]::GetWindowRect($dock,$panel)
    $copyX=$panel[2]-$panel[0]-52
    $copy = (26 -shl 16) + $copyX
    # A disabled or missed copy must never be mistaken for the previous result.
    $sentinel="PDFKA-clipboard-$([Guid]::NewGuid())"
    Set-Clipboard -Value $sentinel
    [void][Win]::SetCursorPos(($panel[0]+$copyX),($panel[1]+26))
    [void][Win]::SendMessage($dock,512,0,$copy)
    [void][Win]::SendMessage($dock,513,1,$copy)
    [void][Win]::SendMessage($dock,514,0,$copy)
    Start-Sleep -Milliseconds 250
    $value=Get-Clipboard -Raw
    if ($value -eq $sentinel) { throw 'Measurement result was not copied (disabled or missed button)' }
    return $value
}
try {
    Start-Sleep -Seconds 4
    $app.Refresh()
    $h=$app.MainWindowHandle
    if ($h -eq [IntPtr]::Zero) { throw 'No snapping test frame' }
    [Win]::SendMessage($h,274,61488,0)
    Start-Sleep -Milliseconds 800
    [Win]::SendMessage($h,273,560,0)
    Start-Sleep -Milliseconds 900
    $dock=[Win]::FindWindowEx($h,0,'PDFKA_MEASUREMENT',0)
    $canvas=[Win]::FindWindowEx($h,0,'SUMATRA_PDF_CANVAS',0)
    if ($dock -eq [IntPtr]::Zero) { throw 'No snapping measurement dock' }
    Save-PdfkaWindow $canvas 'snap-fixture' 2
    $bmp=[Drawing.Bitmap]::new("$pwd/shots/snap-fixture.png")
    try {
        $minX=$bmp.Width; $maxX=-1; $minY=$bmp.Height; $maxY=-1
        for ($y=0;$y -lt $bmp.Height;$y++) {
            for ($x=0;$x -lt $bmp.Width;$x+=2) {
                $c=$bmp.GetPixel($x,$y)
                if ($c.R -gt 150 -and $c.B -gt 150 -and $c.G -lt 80) {
                    $minX=[Math]::Min($minX,$x); $maxX=[Math]::Max($maxX,$x)
                    $minY=[Math]::Min($minY,$y); $maxY=[Math]::Max($maxY,$y)
                }
            }
        }
    } finally { $bmp.Dispose() }
    if (($maxX-$minX) -lt 100 -or ($maxY-$minY) -gt 10) { throw 'Synthetic reference line was not found' }
    $lineY=[int](($minY+$maxY)/2)
    $midX=[int](($minX+$maxX)/2)
    $quarterX=[int](($midX+$maxX)/2)
    Move-SnapCursor $canvas ($minX+2) ($lineY+3)
    Check-SnapMarker $canvas 'snap-endpoint' $minX $lineY
    Save-PdfkaWindow $h 'snap-endpoint' 2
    Click-SnapCursor $canvas ($minX+2) ($lineY+3)
    Move-SnapCursor $canvas ($midX+1) ($lineY+3)
    Check-SnapMarker $canvas 'snap-midpoint' $midX $lineY
    Save-PdfkaWindow $h 'snap-midpoint' 2
    Click-SnapCursor $canvas ($midX+1) ($lineY+3)
    $text=Read-SnapResult $dock
    if ($text -notmatch '^200\.00 pt \(x 200\.00, y 0\.00\)') { throw "Wrong endpoint to midpoint measurement: $text" }
    Save-PdfkaWindow $h 'snap-length' 2

    Move-SnapCursor $canvas ($midX+1) ($lineY+3)
    Click-SnapCursor $canvas ($midX+1) ($lineY+3)
    Move-SnapCursor $canvas $quarterX ($lineY+2)
    Check-SnapMarker $canvas 'snap-line' $quarterX $lineY
    Save-PdfkaWindow $h 'snap-line' 2
    Click-SnapCursor $canvas $quarterX ($lineY+2)
    $text=Read-SnapResult $dock
    if ($text -notmatch '^(\d+\.\d{2}) pt \(x \d+\.\d{2}, y 0\.00\)') { throw "Line projection did not keep y exact: $text" }
    if ([Math]::Abs([double]::Parse($Matches[1],[Globalization.CultureInfo]::InvariantCulture)-100) -gt 3) { throw "Projection length outside tolerance: $text" }
    Save-PdfkaWindow $h 'snap-projection' 2
} finally {
    if (!$app.HasExited) {
        $app.CloseMainWindow()
        if (!$app.WaitForExit(4000)) { $app.Kill() }
    }
}

# Validate real native canvas coordinates on two different reference polygons.
# Sheet 2 contains both an affine content transform and intrinsic PDF rotation.
# The expected lengths and areas are independent of pixel/DPI quantisation.
function Get-ReferenceCorners($canvas,$name) {
    Save-PdfkaWindow $canvas $name 2 | Out-Null
    $image=[Drawing.Bitmap]::new("$pwd/shots/$name.png")
    try {
        $x0=$image.Width; $x1=-1; $y0=$image.Height; $y1=-1
        for ($y=0;$y -lt $image.Height;$y++) {
            for ($x=0;$x -lt $image.Width;$x+=2) {
                $c=$image.GetPixel($x,$y)
                # Reference stroke is 0.85 0 0.85 RGB. Reject the
                # subpixel-coloured link text in the navigation notification.
                if ($c.R -ge 200 -and $c.B -ge 200 -and $c.G -lt 80 -and [Math]::Abs([int]$c.R - [int]$c.B) -le 2) {
                    $x0=[Math]::Min($x0,$x); $x1=[Math]::Max($x1,$x)
                    $y0=[Math]::Min($y0,$y); $y1=[Math]::Max($y1,$y)
                }
            }
        }
        if (($x1-$x0) -lt 65 -or ($y1-$y0) -lt 65) { throw "Reference contour not found: $name" }
        # Bounds are at the outside of a 3pt stroke. Click intentionally
        # slightly inside; snapping must recover the mathematical vertices.
        return @(($x0+2),($y0+2),($x1-2),($y1-2))
    } finally { $image.Dispose() }
}
function Test-ReferencePolygon($canvas,$dock,$corners,$tool,$expected,$name) {
    if (![Win]::SelectTool($dock,$tool)) { throw "Cannot select geometry tool $tool" }
    $points=@(
        @($corners[0],$corners[1]),
        @($corners[2],$corners[1]),
        @($corners[2],$corners[3]),
        @($corners[0],$corners[3]),
        @($corners[0],$corners[1])
    )
    if ($tool -eq 0) { $points=$points[0..1] }
    foreach ($point in $points) {
        Move-SnapCursor $canvas $point[0] $point[1] | Out-Null
        Click-SnapCursor $canvas $point[0] $point[1] | Out-Null
    }
    Save-PdfkaWindow $h "$name-before-copy" 2 | Out-Null
    $actual=Read-SnapResult $dock
    if ($actual -notmatch '^([0-9.]+) pt') { throw "No numeric geometry result: $actual" }
    $value=[double]::Parse($Matches[1],[Globalization.CultureInfo]::InvariantCulture)
    if ([Math]::Abs($value-$expected) -gt 0.01) { throw "$name expected $expected, got $actual" }
    Save-PdfkaWindow $h $name 2 | Out-Null
    return $value
}
$geometryProfile=Join-Path $sample 'geometry'
New-Item -Type Directory $geometryProfile | Out-Null
$app=Start-Process .\dist\SumatraPDF.exe -ArgumentList "-for-testing -lang ru -appdata `"$geometryProfile`" -view `"single page`" -zoom fitpage Geometry-plan.pdf" -PassThru
$geometryResults=@()
try {
    Start-Sleep -Seconds 4
    $app.Refresh()
    $h=$app.MainWindowHandle
    if ($h -eq [IntPtr]::Zero) { throw 'No analytical geometry frame' }
    [void][Win]::SendMessage($h,274,61488,0)
    Start-Sleep -Milliseconds 800
    [void][Win]::SendMessage($h,273,560,0)
    Start-Sleep -Milliseconds 900
    $dock=[Win]::FindWindowEx($h,0,'PDFKA_MEASUREMENT',0)
    $canvas=[Win]::FindWindowEx($h,0,'SUMATRA_PDF_CANVAS',0)
    if ($dock -eq [IntPtr]::Zero -or $canvas -eq [IntPtr]::Zero) { throw 'No analytical geometry controls' }
    foreach ($page in 1,2) {
        if ($page -eq 2) {
            [void][Win]::SendMessage($h,273,259,0)
            Start-Sleep -Milliseconds 900
        }
        # Re-resolve both native handles after page navigation.
        $dock=[Win]::FindWindowEx($h,0,'PDFKA_MEASUREMENT',0)
        $canvas=[Win]::FindWindowEx($h,0,'SUMATRA_PDF_CANVAS',0)
        if ($dock -eq [IntPtr]::Zero -or $canvas -eq [IntPtr]::Zero) { throw "Missing geometry controls on sheet $page" }
        $corners=Get-ReferenceCorners $canvas "geometry-sheet-$page"
        Write-Host "Sheet $page corners: $($corners -join ',')"
        $expectedLength=if ($page -eq 1) { 400 } else { 200 }
        $expectedPerimeter=if ($page -eq 1) { 1120 } else { 1000 }
        $expectedArea=if ($page -eq 1) { 64000 } else { 60000 }
        $length=Test-ReferencePolygon $canvas $dock $corners 0 $expectedLength "geometry-length-$page"
        $perimeter=Test-ReferencePolygon $canvas $dock $corners 6 $expectedPerimeter "geometry-perimeter-$page"
        $area=Test-ReferencePolygon $canvas $dock $corners 5 $expectedArea "geometry-area-$page"
        $geometryResults+=@{page=$page; length_pt=$length; perimeter_pt=$perimeter; area_pt2=$area}
    }
    # Return to sheet one: the last completed measurement must be its own area.
    [void][Win]::SendMessage($h,273,260,0)
    Start-Sleep -Milliseconds 800
    if ((Read-SnapResult $dock) -notmatch '^64000\.00 pt') { throw 'Wrong measurement after returning to sheet 1' }
    Save-PdfkaWindow $h 'geometry-return' 2
    $geometryResults | ConvertTo-Json | Set-Content 'shots/geometry-results.json' -Encoding utf8
} finally {
    if (!$app.HasExited) {
        $app.CloseMainWindow()
        if (!$app.WaitForExit(4000)) { $app.Kill() }
    }
}

Remove-Item -LiteralPath $sample -Recurse -Force

# Keep the UI smoke test and performance data in the same artifact.
# Every launch has its own profile. No customer documents are used in CI.
python tests/test_benchmark.py
if ($LASTEXITCODE -ne 0) { throw "Benchmark protocol checks failed" }
python tests/benchmark.py --exe dist/SumatraPDF.exe --output shots/performance.json
if ($LASTEXITCODE -ne 0) { throw "Drawing benchmark failed ($LASTEXITCODE)" }
