# Saves each page of a PDF as page-001.png, page-002.png ... with the PDF support built into Windows.
# Prints the number of pages. Used by pdf.py.
param([string]$Pdf, [string]$Out, [int]$MaxPages)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Storage.StorageFolder, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Data.Pdf.PdfDocument, Windows.Data.Pdf, ContentType = WindowsRuntime]

# PowerShell 5.1 cannot await Windows Runtime calls, so turn them into .NET tasks.
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 }
$forResult = @($asTask | Where-Object { $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
$forAction = @($asTask | Where-Object { $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncAction' })[0]
function Wait-Result($Operation, [Type]$Type) {
  $task = $forResult.MakeGenericMethod($Type).Invoke($null, @($Operation)); $task.Wait(); $task.Result
}

$file = Wait-Result ([Windows.Storage.StorageFile]::GetFileFromPathAsync($Pdf)) ([Windows.Storage.StorageFile])
$doc = Wait-Result ([Windows.Data.Pdf.PdfDocument]::LoadFromFileAsync($file)) ([Windows.Data.Pdf.PdfDocument])
if ($doc.PageCount -le $MaxPages) {
  $folder = Wait-Result ([Windows.Storage.StorageFolder]::GetFolderFromPathAsync($Out)) ([Windows.Storage.StorageFolder])
  for ($i = 0; $i -lt $doc.PageCount; $i++) {
    $page = $doc.GetPage($i)
    $options = New-Object Windows.Data.Pdf.PdfPageRenderOptions
    $scale = 1600 / [Math]::Max($page.Size.Width, $page.Size.Height)
    $options.DestinationWidth = [Math]::Max(1, [Math]::Round($page.Size.Width * $scale))
    $png = Wait-Result ($folder.CreateFileAsync(('page-{0:d3}.png' -f ($i + 1)))) ([Windows.Storage.StorageFile])
    $stream = Wait-Result ($png.OpenAsync([Windows.Storage.FileAccessMode]::ReadWrite)) ([Windows.Storage.Streams.IRandomAccessStream])
    $forAction.Invoke($null, @($page.RenderToStreamAsync($stream, $options))).Wait()
    $stream.Dispose(); $page.Dispose()
  }
}
Write-Output $doc.PageCount
