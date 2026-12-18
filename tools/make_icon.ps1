# Builds icon.ico (16-256 px): two white arrows (one file becoming another)
# on a rounded violet tile, File Converter's own colour.
#   powershell -NoProfile -ExecutionPolicy Bypass -File tools\make_icon.ps1
# Sizes up to 48 px are stored as classic bitmaps, 64 px and up as PNG.

$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$sizes = 16, 20, 24, 32, 40, 48, 64, 128, 256
$images = @()

foreach ($s in $sizes) {
    $bmp = New-Object System.Drawing.Bitmap $s, $s, ([System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.PixelOffsetMode = [System.Drawing.Drawing2D.PixelOffsetMode]::HighQuality
    $g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::HighQuality
    $g.Clear([System.Drawing.Color]::Transparent)

    # Rounded violet tile
    $r = [Math]::Max(2.0, $s * 0.2)
    $d = $r * 2
    $e = $s - 0.5
    $path = New-Object System.Drawing.Drawing2D.GraphicsPath
    $path.AddArc(0, 0, $d, $d, 180, 90)
    $path.AddArc($e - $d, 0, $d, $d, 270, 90)
    $path.AddArc($e - $d, $e - $d, $d, $d, 0, 90)
    $path.AddArc(0, $e - $d, $d, $d, 90, 90)
    $path.CloseFigure()
    $violet = New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::FromArgb(255, 124, 58, 237))
    $g.FillPath($violet, $path)
    $violet.Dispose(); $path.Dispose()

    # Two arrows: right along the top, left along the bottom
    $w = [Math]::Max(1.6, $s * 0.085)
    $pen = New-Object System.Drawing.Pen ([System.Drawing.Color]::White), $w
    $pen.StartCap = [System.Drawing.Drawing2D.LineCap]::Round
    $pen.EndCap = [System.Drawing.Drawing2D.LineCap]::Round
    $pen.LineJoin = [System.Drawing.Drawing2D.LineJoin]::Round
    $m = $s * 0.22; $x1 = $m; $x2 = $s - $m; $h = $s * 0.13
    foreach ($row in @(@(($s * 0.36), 1), @(($s * 0.64), -1))) {
        $y = $row[0]; $dir = $row[1]
        $tip = if ($dir -gt 0) { $x2 } else { $x1 }
        $g.DrawLine($pen, [single]$x1, [single]$y, [single]$x2, [single]$y)
        $back = $tip - $dir * $h
        $pts = [System.Drawing.PointF[]]@(
            (New-Object System.Drawing.PointF ([single]$back), ([single]($y - $h))),
            (New-Object System.Drawing.PointF ([single]$tip), ([single]$y)),
            (New-Object System.Drawing.PointF ([single]$back), ([single]($y + $h))))
        $g.DrawLines($pen, $pts)
    }
    $pen.Dispose()
    $g.Dispose()
    if ($s -ge 64) {
        $ms = New-Object System.IO.MemoryStream
        $bmp.Save($ms, [System.Drawing.Imaging.ImageFormat]::Png)
        $data = $ms.ToArray()
    } else {
        # BITMAPINFOHEADER + bottom-up BGRA pixels + 1-bit AND mask
        $rect = New-Object System.Drawing.Rectangle 0, 0, $s, $s
        $lock = $bmp.LockBits($rect, [System.Drawing.Imaging.ImageLockMode]::ReadOnly,
                              [System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
        $pixels = New-Object byte[] ($s * $s * 4)
        [System.Runtime.InteropServices.Marshal]::Copy($lock.Scan0, $pixels, 0, $pixels.Length)
        $bmp.UnlockBits($lock)
        $maskRow = [int]([Math]::Ceiling($s / 32.0) * 4)
        $ms = New-Object System.IO.MemoryStream
        $w = New-Object System.IO.BinaryWriter $ms
        $w.Write([int]40); $w.Write([int]$s); $w.Write([int]($s * 2))
        $w.Write([int16]1); $w.Write([int16]32); $w.Write([int]0)
        $w.Write([int]($s * $s * 4 + $maskRow * $s))
        $w.Write([int]0); $w.Write([int]0); $w.Write([int]0); $w.Write([int]0)
        for ($y = $s - 1; $y -ge 0; $y--) { $w.Write($pixels, $y * $s * 4, $s * 4) }
        $w.Write((New-Object byte[] ($maskRow * $s)))  # alpha channel decides transparency
        $w.Flush()
        $data = $ms.ToArray()
    }
    $bmp.Dispose()
    $images += ,@($s, $data)
}

$out = New-Object System.IO.MemoryStream
$w = New-Object System.IO.BinaryWriter $out
$w.Write([int16]0); $w.Write([int16]1); $w.Write([int16]$images.Count)
$offset = 6 + 16 * $images.Count
foreach ($img in $images) {
    $s = $img[0]; $len = $img[1].Length
    $dim = if ($s -ge 256) { 0 } else { $s }
    $w.Write([byte]$dim); $w.Write([byte]$dim); $w.Write([byte]0); $w.Write([byte]0)
    $w.Write([int16]1); $w.Write([int16]32); $w.Write([int]$len); $w.Write([int]$offset)
    $offset += $len
}
foreach ($img in $images) { $w.Write($img[1]) }
$w.Flush()
[System.IO.File]::WriteAllBytes((Join-Path $root 'icon.ico'), $out.ToArray())
Write-Host "icon.ico written: $($images.Count) sizes, $($out.Length) bytes"
