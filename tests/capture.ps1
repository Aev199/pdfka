Add-Type -AssemblyName System.Drawing
Add-Type @'
using System;
using System.Runtime.InteropServices;
public class Win {
  [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr h, IntPtr dc, uint flags);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h,[Out] int[] rect);
  [DllImport("user32.dll",CharSet=CharSet.Unicode)] public static extern IntPtr FindWindowEx(IntPtr parent,IntPtr prev,string cls,string title);
  [DllImport("user32.dll")] public static extern IntPtr SendMessage(IntPtr h,int msg,IntPtr w,IntPtr l);
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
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

foreach ($mode in 1,0) {
    $env:SUMATRA_WORKSPACE_PROTOTYPE="$mode"
    $p = Start-Process .\dist\SumatraPDF.exe -ArgumentList '-for-testing -lang ru -zoom fitpage Site-plan.pdf' -PassThru
    try {
        Start-Sleep -Seconds 5
        $p.Refresh()
        $h = $p.MainWindowHandle
        if ($h -eq [IntPtr]::Zero) { throw "Missing frame, exit code $($p.ExitCode)" }
        Save-PdfkaWindow $h "open-$mode" 2
        $bar = [Win]::FindWindowEx($h,0,'SUMATRA_VIRT_TOOLBAR',$null)
        if ($bar -eq [IntPtr]::Zero) { throw 'No toolbar' }
        $r = [int[]]::new(4)
        [Win]::GetWindowRect($bar,$r)
        $r | Out-File "shots/bounds-$mode.txt"
        $top = [Win]::FindWindowEx($h,0,'PDFKA_WORKSPACE',$null)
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
            $y = $r[3]-$r[1]-17
            foreach ($x in 118,186,252,42) {
                $pt = ($y*65536)+$x
                [Win]::SendMessage($bar,512,0,$pt)
                [Win]::SendMessage($bar,513,1,$pt)
                [Win]::SendMessage($bar,514,0,$pt)
                [Win]::SendMessage($bar,512,0,65537)
                Start-Sleep -Milliseconds 750
                Save-PdfkaWindow $bar "tools-$x" 2
                Save-PdfkaWindow $h "window-$x" 2
            }
            $hashes = @(Get-ChildItem shots/tools-*.png | Get-FileHash | Select-Object -ExpandProperty Hash -Unique)
            if ($hashes.Count -ne 4) { throw 'Expected four distinct toolbar captures' }
            [Win]::SendMessage($h,273,528,0)
            Start-Sleep -Seconds 1
            Save-PdfkaWindow $h 'navigation' 2
        }
    } finally {
        if (!$p.HasExited) {
            $p.CloseMainWindow()
            if (!$p.WaitForExit(3000)) { $p.Kill() }
        }
    }
}
