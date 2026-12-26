# Persistent local Windows OCR worker. Each message contains a grayscale image, no filenames.
$ErrorActionPreference = "Stop"
[Console]::InputEncoding = [System.Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrResult,Windows.Foundation,ContentType=WindowsRuntime]
$null = [Windows.Globalization.Language,Windows.Globalization,ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.SoftwareBitmap,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapPixelFormat,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
$taskMethod = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation' + [char]96 + '1'
} | Select-Object -First 1
$waitResult = $taskMethod.MakeGenericMethod([Windows.Media.Ocr.OcrResult])
$engines = @{}
$languages = @('en-US')
if ($env:MIDWAY_OCR_CLIENT -ne 'en') { $languages += 'ru' }
foreach ($tag in $languages) {
    $engines[$tag] = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage([Windows.Globalization.Language]::new($tag))
    if (!$engines[$tag]) { throw "Windows OCR unavailable: $tag" }
}
[Console]::WriteLine('READY')
while ($null -ne ($line = [Console]::ReadLine())) {
    $bitmap = $null
    try {
        $tag, $w, $h, $data = $line.Split(' ', 4)
        if ($data.StartsWith('!')) {
            $source = [IO.MemoryStream]::new([Convert]::FromBase64String($data.Substring(1)), $false)
            $stream = [IO.Compression.DeflateStream]::new($source, [IO.Compression.CompressionMode]::Decompress)
            try {
                $pixels = [byte[]]::new([int]$w * [int]$h)
                $offset = 0
                while ($offset -lt $pixels.Length) {
                    $n = $stream.Read($pixels, $offset, $pixels.Length - $offset)
                    if ($n -le 0) { throw "Incomplete OCR frame" }
                    $offset += $n
                }
                if ($stream.ReadByte() -ne -1) { throw "Unexpected OCR frame size" }
            } finally {
                $stream.Dispose()
                $source.Dispose()
            }
        } else {
            $pixels = [Convert]::FromBase64String($data)
        }
        $buffer = [System.Runtime.InteropServices.WindowsRuntime.WindowsRuntimeBufferExtensions]::AsBuffer($pixels)
        $bitmap = [Windows.Graphics.Imaging.SoftwareBitmap]::CreateCopyFromBuffer($buffer,[Windows.Graphics.Imaging.BitmapPixelFormat]::Gray8,[int]$w,[int]$h)
        $op = $engines[$tag].RecognizeAsync($bitmap)
        $result = $waitResult.Invoke($null,@($op)).GetAwaiter().GetResult()
        $words = @(foreach ($row in $result.Lines) {
            foreach ($word in $row.Words) {
                $box = $word.BoundingRect
                ,@([int]$box.X,[int]$box.Y,[int]$box.Width,[int]$box.Height,$word.Text)
            }
        })
        [Console]::WriteLine((ConvertTo-Json -Compress -Depth 4 -InputObject @{words=@($words)}))
    } catch {
        [Console]::WriteLine((ConvertTo-Json -Compress -InputObject @{error=$_.Exception.Message}))
    } finally {
        if ($bitmap) { $bitmap.Dispose() }
    }
}
